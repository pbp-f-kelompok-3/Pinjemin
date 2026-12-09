import uuid
from datetime import timedelta
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.test import Client, TestCase
from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APIClient

from barang.models import Barang, Lokasi
from categories.models import Category
from transaksi.models import Pesanan


class OrderAPITests(TestCase):
    @classmethod
    def setUpTestData(cls):
        users = get_user_model().objects
        cls.borrower = users.create_user(username="api-borrower")
        cls.owner = users.create_user(username="api-owner")
        cls.stranger = users.create_user(username="api-stranger")
        cls.item = Barang.objects.create(
            pemilik=cls.owner, nama_barang="Kamera", foto_utama="camera.jpg",
            deskripsi="Kamera untuk demo", kategori=Category.objects.create(name="Kamera"),
            lokasi=Lokasi.objects.create(nama_area="Kampus UI", short_label="UI", patokan="Gerbang"),
            jenis_penawaran="gratis", tarif_per_hari=0,
        )

    def setUp(self):
        self.api = APIClient()
        self.orders = reverse("transaksi_api:list")
        self.start = (timezone.now() + timedelta(days=4)).isoformat()

    def draft(self, **overrides):
        data = {"barang_id": self.item.pk, "mulai": self.start, "durasi": 2, **overrides}
        response = self.api.post(self.orders, data, format="json")
        self.assertEqual(response.status_code, 201, response.content)
        return response.json()

    def order_url(self, order, action="detail"):
        return reverse(f"transaksi_api:{action}", args=[order["id"]])

    def test_free_order_is_shared_with_web_and_follows_both_roles(self):
        self.api.force_login(self.borrower)
        draft_id = str(uuid.uuid4())
        draft = self.draft(draft_id=draft_id)
        self.assertEqual(self.draft(draft_id=draft_id)["id"], draft_id)
        self.assertEqual(Pesanan.objects.count(), 1)
        self.assertEqual(set(draft["actions"]), {"edit", "delete", "submit"})
        self.assertIsNone(draft["pickup_location"])
        self.assertIsNone(draft["whatsapp_url"])
        self.api.force_login(self.owner)
        self.assertEqual(self.api.get(self.order_url(draft)).status_code, 404)
        self.assertEqual(self.api.get(self.orders).json()["results"], [])

        self.api.force_login(self.borrower)
        confirmed = self.api.post(self.order_url(draft, "submit")).json()
        self.assertEqual(confirmed["status"], Pesanan.Status.CONFIRMED)
        self.assertEqual(confirmed["total"], 0)
        self.assertIsNone(confirmed["payment_status"])
        self.assertIn("Gerbang", confirmed["pickup_location"])
        self.assertEqual(self.api.post(self.order_url(draft, "return")).status_code, 400)
        self.assertEqual(self.api.post(self.order_url(draft, "receive")).status_code, 200)

        self.api.force_login(self.owner)
        incoming = self.api.get(self.orders).json()["results"][0]
        self.assertEqual(incoming["id"], draft["id"])
        self.assertEqual(incoming["role"], "owner")
        self.assertEqual(incoming["actions"], ["return"])
        web = self.api.get(reverse("transaksi:masuk"))
        self.assertTrue(any(str(order.pk) == draft["id"] for order in web.context["orders"]))
        returned = self.api.post(self.order_url(draft, "return")).json()
        self.assertEqual(returned["status"], Pesanan.Status.COMPLETED)

    def test_session_permissions_and_draft_edit_and_delete(self):
        self.assertEqual(self.api.get(self.orders).status_code, 401)
        self.api.force_login(self.borrower)
        draft = self.draft()
        url = self.order_url(draft)
        csrf_client = Client(enforce_csrf_checks=True)
        csrf_client.force_login(self.borrower)
        self.assertEqual(csrf_client.delete(url).status_code, 403)

        self.api.force_login(self.stranger)
        self.assertEqual(self.api.get(url).status_code, 404)
        self.assertEqual(self.api.post(self.order_url(draft, "cancel")).status_code, 404)
        self.api.force_login(self.borrower)
        changes = {"mulai": self.start, "durasi": 3}
        self.assertEqual(self.api.patch(url, changes, format="json").json()["durasi"], 3)
        self.assertEqual(self.api.delete(url).status_code, 204)
        self.assertFalse(Pesanan.objects.filter(pk=draft["id"]).exists())

    @patch("transaksi.gateway.create_session")
    @patch("transaksi.gateway.status")
    def test_rental_payment_uses_server_total_and_reconciles(self, status, create_session):
        self.item.jenis_penawaran = "sewa"
        self.item.tarif_per_hari = 25000
        self.item.save()
        create_session.return_value = {
            "token": "sandbox-token", "redirect_url": "https://app.sandbox.midtrans.com/snap/v4/redirection/test",
        }

        self.api.force_login(self.borrower)
        draft = self.draft(total=1)
        waiting = self.api.post(self.order_url(draft, "submit")).json()
        self.assertEqual(waiting["status"], Pesanan.Status.WAITING)
        self.assertEqual(waiting["total"], 50000)
        self.assertEqual(self.api.post(self.order_url(draft, "receive")).status_code, 400)
        pay = self.api.post(self.order_url(draft, "pay"))
        self.assertEqual(pay.json()["payment_url"], create_session.return_value["redirect_url"])

        payment = Pesanan.objects.get(pk=draft["id"]).pembayaran.get(aktif=True)
        status.return_value = {
            "order_id": payment.gateway_order_id, "gross_amount": "50000", "transaction_status": "settlement",
            "settlement_time": timezone.localtime().strftime("%Y-%m-%d %H:%M:%S"),
        }
        paid = self.api.post(self.order_url(draft, "check-payment")).json()
        self.assertEqual(paid["status"], Pesanan.Status.CONFIRMED)
        self.assertIn("receive", paid["actions"])

        # Setelah diterima dan dikembalikan (selesai), check-payment hilang dan ulasan tersedia.
        self.assertEqual(self.api.post(self.order_url(draft, "receive")).status_code, 200)
        self.api.force_login(self.owner)
        completed_owner = self.api.post(self.order_url(draft, "return")).json()
        self.assertEqual(completed_owner["status"], Pesanan.Status.COMPLETED)
        self.assertNotIn("check-payment", completed_owner["actions"])
        self.assertEqual(
            self.api.post(self.order_url(draft, "review"), {"rating": 5, "komentar": "Bagus"}, format="json").status_code,
            400,
        )

        self.api.force_login(self.borrower)
        completed_borrower = self.api.get(self.order_url(draft)).json()
        self.assertNotIn("check-payment", completed_borrower["actions"])
        self.assertIn("review", completed_borrower["actions"])
        reviewed = self.api.post(
            self.order_url(draft, "review"),
            {"rating": 5, "komentar": "Barang terawat dan pemilik ramah."},
            format="json",
        ).json()
        self.assertEqual(reviewed["review"]["rating"], 5)
        self.assertEqual(reviewed["review"]["komentar"], "Barang terawat dan pemilik ramah.")
        self.assertNotIn("review", reviewed["actions"])
        # Website detail juga menyembunyikan tombol Periksa status pembayaran saat selesai.
        web_detail = self.api.get(reverse("transaksi:detail", args=[draft["id"]]))
        self.assertEqual(web_detail.status_code, 200)
        self.assertNotContains(web_detail, "Periksa status pembayaran")
