"""
Unit Tests untuk Modul Manajemen Barang (Fauzan Taqiy Santosa - NPM: 2506607272)
Sesuai Rubrik Penilaian Proyek Pemrograman Berbasis Platform (PBP) Fasilkom UI
"""

import io
from PIL import Image
from django.test import TestCase, Client, override_settings
from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.exceptions import ValidationError
from django.urls import reverse
from django.utils import timezone
from datetime import timedelta
from decimal import Decimal
from tempfile import TemporaryDirectory
from unittest.mock import patch

from rest_framework.test import APIClient, APITestCase

from accounts.models import Profile
from barang.models import Kategori, Lokasi, Barang
from categories.models import Category
from locations.models import PickupLocation
from transaksi.models import Pesanan, Ulasan

User = get_user_model()


def generate_test_image():
    """Menghasilkan file gambar dummy dalam format in-memory PNG."""
    file = io.BytesIO()
    image = Image.new('RGB', (100, 100), color='blue')
    image.save(file, 'png')
    file.seek(0)
    return SimpleUploadedFile("test_foto.png", file.read(), content_type="image/png")


class BarangModelTest(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username="fauzan_test", password="testpassword123")
        self.kategori, _ = Category.objects.get_or_create(name="Elektronik Kost")
        self.lokasi = Lokasi.objects.create(
            nama_area="Area Kutek UI",
            short_label="Kutek UI",
            patokan="Dekat Alfamart Kutek"
        )

    def test_kategori_str(self):
        self.assertEqual(str(self.kategori), "Elektronik Kost")

    def test_lokasi_str(self):
        self.assertIn("Kutek UI", str(self.lokasi))

    def test_create_barang_sewa_valid(self):
        barang = Barang.objects.create(
            pemilik=self.user,
            nama_barang="Setrika Uap Philips",
            foto_utama=generate_test_image(),
            deskripsi="Setrika uap kondisi mulus 95%, watt rendah.",
            kategori=self.kategori,
            jenis_penawaran="sewa",
            tarif_per_hari=25000,
            lokasi=self.lokasi
        )
        self.assertEqual(barang.tarif_per_hari, 25000)
        self.assertEqual(barang.tarif_formatted, "25.000")
        self.assertTrue(barang.can_be_deleted())

    def test_create_barang_gratis_auto_zero(self):
        barang = Barang.objects.create(
            pemilik=self.user,
            nama_barang="Obeng Presisi Set",
            foto_utama=generate_test_image(),
            deskripsi="Dipinjamkan gratis untuk sesama anak kost.",
            kategori=self.kategori,
            jenis_penawaran="gratis",
            tarif_per_hari=50000,  # otomatis di-reset ke 0 oleh clean()
            lokasi=self.lokasi
        )
        self.assertEqual(barang.tarif_per_hari, 0)
        self.assertEqual(barang.tarif_formatted, "0")

    def test_barang_sewa_invalid_zero_price(self):
        barang = Barang(
            pemilik=self.user,
            nama_barang="Kamera DSLR Canon",
            foto_utama=generate_test_image(),
            deskripsi="Kamera sewa.",
            kategori=self.kategori,
            jenis_penawaran="sewa",
            tarif_per_hari=0,
            lokasi=self.lokasi
        )
        with self.assertRaises(ValidationError):
            barang.full_clean()

    def test_can_be_deleted_when_not_borrowed(self):
        barang = Barang.objects.create(
            pemilik=self.user,
            nama_barang="Jas Sidang Hitam",
            foto_utama=generate_test_image(),
            deskripsi="Jas sidang pria ukuran L.",
            kategori=self.kategori,
            jenis_penawaran="sewa",
            tarif_per_hari=30000,
            lokasi=self.lokasi
        )
        self.assertFalse(barang.is_sedang_dipinjam)
        self.assertTrue(barang.can_be_deleted())


class BarangViewTest(TestCase):
    def setUp(self):
        self.client = Client(SERVER_NAME='localhost')
        self.user = User.objects.create_user(username="fauzan_mhs", password="password123")
        self.kategori = Category.objects.create(name="Pakaian")
        self.lokasi = Lokasi.objects.create(nama_area="Barel UI", short_label="Barel UI", patokan="Dekat Kober")
        self.barang = Barang.objects.create(
            pemilik=self.user,
            nama_barang="Kemeja Putih Formal",
            foto_utama=generate_test_image(),
            deskripsi="Kemeja putih lengan panjang untuk sidang.",
            kategori=self.kategori,
            jenis_penawaran="sewa",
            tarif_per_hari=20000,
            lokasi=self.lokasi
        )

    def test_dashboard_unauthenticated_redirects(self):
        response = self.client.get(reverse('barang:dashboard'))
        self.assertEqual(response.status_code, 302)
        self.assertIn('/akun/login/', response.url)

    def test_dashboard_authenticated_success(self):
        self.client.force_login(self.user)
        response = self.client.get(reverse('barang:dashboard'))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Kemeja Putih Formal")

    def test_tambah_barang_page_accessible(self):
        self.client.force_login(self.user)
        response = self.client.get(reverse('barang:tambah'))
        self.assertEqual(response.status_code, 200)

    def test_tambah_barang_post_success(self):
        self.client.force_login(self.user)
        data = {
            'nama_barang': 'Kalkulator Casio FX-991EX',
            'foto_utama': generate_test_image(),
            'deskripsi': 'Kalkulator scientific untuk ujian Teknik & Fasilkom.',
            'kategori': self.kategori.pk,
            'jenis_penawaran': 'sewa',
            'tarif_per_hari': 15000,
            'lokasi': self.lokasi.pk,
        }
        response = self.client.post(reverse('barang:tambah'), data)
        self.assertEqual(response.status_code, 302)
        self.assertTrue(Barang.objects.filter(nama_barang='Kalkulator Casio FX-991EX').exists())

    def test_xss_protection_strips_html(self):
        self.client.force_login(self.user)
        data = {
            'nama_barang': '<b>Kamera Canon</b>',
            'foto_utama': generate_test_image(),
            'deskripsi': '<i>Kondisi mulus sekali</i>',
            'kategori': self.kategori.pk,
            'jenis_penawaran': 'sewa',
            'tarif_per_hari': 50000,
            'lokasi': self.lokasi.pk,
        }
        response = self.client.post(reverse('barang:tambah'), data)
        self.assertEqual(response.status_code, 302)
        barang = Barang.objects.get(tarif_per_hari=50000)
        self.assertEqual(barang.nama_barang, 'Kamera Canon')
        self.assertEqual(barang.deskripsi, 'Kondisi mulus sekali')

    def test_edit_barang_post_success(self):
        self.client.force_login(self.user)
        data = {
            'nama_barang': 'Kemeja Putih Formal (Size L)',
            'deskripsi': 'Sudah di-laundry wangi.',
            'kategori': self.kategori.pk,
            'jenis_penawaran': 'sewa',
            'tarif_per_hari': 25000,
            'lokasi': self.lokasi.pk,
            'status_penawaran': 'aktif',
        }
        response = self.client.post(reverse('barang:edit', kwargs={'pk': self.barang.pk}), data)
        self.assertEqual(response.status_code, 302)
        self.barang.refresh_from_db()
        self.assertEqual(self.barang.nama_barang, 'Kemeja Putih Formal (Size L)')

    def test_hapus_barang_success(self):
        self.client.force_login(self.user)
        response = self.client.post(reverse('barang:hapus', kwargs={'pk': self.barang.pk}))
        self.assertEqual(response.status_code, 302)
        self.assertFalse(Barang.objects.filter(pk=self.barang.pk).exists())

    def test_hapus_barang_ajax_success(self):
        self.client.force_login(self.user)
        response = self.client.post(reverse('barang:hapus_ajax', kwargs={'pk': self.barang.pk}))
        self.assertEqual(response.status_code, 200)
        json_data = response.json()
        self.assertEqual(json_data['status'], 'success')
        self.assertFalse(Barang.objects.filter(pk=self.barang.pk).exists())

    def test_hapus_barang_ajax_unauthorized_user(self):
        other_user = User.objects.create_user(username="other", password="password")
        self.client.force_login(other_user)
        response = self.client.post(reverse('barang:hapus_ajax', kwargs={'pk': self.barang.pk}))
        self.assertEqual(response.status_code, 404)
        self.assertTrue(Barang.objects.filter(pk=self.barang.pk).exists())


class BarangAPITest(TestCase):
    def setUp(self):
        self.client = Client(SERVER_NAME='localhost')
        self.user = User.objects.create_user(username="api_user", password="password123")
        self.kategori = Category.objects.create(name="Buku")
        self.lokasi = Lokasi.objects.create(nama_area="Pocin", short_label="Pocin", patokan="Stasiun Pocin")
        self.barang = Barang.objects.create(
            pemilik=self.user,
            nama_barang="Buku Algoritma & Struktur Data",
            foto_utama=generate_test_image(),
            deskripsi="Buku teks kuliah Fasilkom UI.",
            kategori=self.kategori,
            jenis_penawaran="gratis",
            tarif_per_hari=0,
            lokasi=self.lokasi
        )

    def test_show_json(self):
        response = self.client.get(reverse('barang:show_json'))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response['Content-Type'], 'application/json')
        self.assertContains(response, "Buku Algoritma & Struktur Data")

    def test_show_json_by_id(self):
        response = self.client.get(reverse('barang:show_json_by_id', kwargs={'pk': self.barang.pk}))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response['Content-Type'], 'application/json')
        self.assertContains(response, "Buku Algoritma & Struktur Data")

    def test_show_xml(self):
        response = self.client.get(reverse('barang:show_xml'))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response['Content-Type'], 'application/xml')
        self.assertContains(response, "<django-objects")


class BarangMobileAPITest(APITestCase):
    @classmethod
    def setUpClass(cls):
        media = TemporaryDirectory()
        cls.addClassCleanup(media.cleanup)
        settings = override_settings(MEDIA_ROOT=media.name)
        settings.enable()
        cls.addClassCleanup(settings.disable)
        super().setUpClass()

    @classmethod
    def setUpTestData(cls):
        cls.owner = User.objects.create_user(username='barang-mobile-owner')
        cls.other = User.objects.create_user(username='barang-mobile-other')
        cls.category = Category.objects.create(name='Buku')
        cls.location = Lokasi.objects.create(nama_area='Pocin', short_label='Pocin', patokan='Stasiun')
        cls.pickup = PickupLocation.objects.create(
            owner=cls.owner, label='Kos', address='Kukusan',
            latitude=Decimal('-6.36'), longitude=Decimal('106.83'),
        )
        cls.item = Barang.objects.create(
            pemilik=cls.owner, nama_barang='Alat tulis', deskripsi='Kondisi baik.',
            kategori=cls.category, lokasi=cls.location, foto_utama=generate_test_image(),
            jenis_penawaran='gratis', status_penawaran='nonaktif',
        )

    def setUp(self):
        self.list_url = reverse('barang:api_barang')
        self.detail_url = reverse('barang:api_detail_barang', args=[self.item.pk])
        self.choices_url = reverse('barang:api_pilihan_barang')

    def create_payload(self, **changes):
        return {
            'nama_barang': 'Buku kuliah', 'deskripsi': 'Buku dalam kondisi baik.',
            'kategori': self.category.pk, 'jenis_penawaran': 'gratis',
            'pickup_location': self.pickup.pk, 'foto_utama': generate_test_image(), **changes,
        }

    def add_order(self, status):
        now = timezone.now()
        return Pesanan.objects.create(
            barang=self.item, pemilik=self.owner, peminjam=self.other,
            mulai=now, selesai=now + timedelta(days=1), durasi=1,
            nama_barang=self.item.nama_barang, status=status,
        )

    def test_anonymous_is_denied(self):
        for url in (self.list_url, self.detail_url, self.choices_url):
            self.assertEqual(self.client.get(url).status_code, 403)
        self.assertEqual(self.client.post(self.list_url, {}, format='multipart').status_code, 403)
        self.assertEqual(self.client.patch(self.detail_url, {}, format='multipart').status_code, 403)
        self.assertEqual(self.client.delete(self.detail_url).status_code, 403)

    def test_other_account_cannot_see_or_mutate_item(self):
        self.client.force_login(self.other)
        self.assertEqual(self.client.get(self.list_url).json(), [])
        self.assertEqual(self.client.get(self.detail_url).status_code, 404)
        self.assertEqual(self.client.patch(self.detail_url, {'nama_barang': 'Changed'}).status_code, 404)
        self.assertEqual(self.client.delete(self.detail_url).status_code, 404)
        self.item.refresh_from_db()
        self.assertEqual(self.item.nama_barang, 'Alat tulis')

    def test_list_contract_ordering_and_category_choices(self):
        self.client.force_login(self.owner)
        created = self.client.post(self.list_url, self.create_payload(), format='multipart')
        self.assertEqual(created.status_code, 201, created.data)
        latest, older = self.client.get(self.list_url).json()
        self.assertEqual(latest['id'], created.json()['id'])
        self.assertEqual(older, self.client.get(self.detail_url).json())
        self.assertEqual(older['id'], self.item.pk)
        self.assertEqual(older['status_penawaran'], 'nonaktif')
        self.assertEqual(older['kategori'], self.category.pk)
        self.assertEqual(older['kategori_nama'], 'Buku')
        self.assertEqual(older['lokasi'], self.location.pk)
        self.assertEqual(older['lokasi_label'], 'Pocin')
        self.assertTrue(older['foto_utama'].startswith('/media/'))
        choices = self.client.get(self.choices_url).json()
        self.assertIn({'id': self.category.pk, 'nama': 'Buku'}, choices)
        self.assertEqual({row['id'] for row in choices}, set(Category.objects.values_list('id', flat=True)))

    def test_create_uses_session_owner_and_saved_location_snapshot(self):
        self.client.force_login(self.owner)
        response = self.client.post(
            self.list_url, self.create_payload(nama_barang='<b>Buku kuliah</b>', tarif_per_hari=500),
            format='multipart',
        )
        self.assertEqual(response.status_code, 201, response.data)
        data = response.json()
        self.assertEqual(data['nama_barang'], 'Buku kuliah')
        self.assertEqual(data['tarif_per_hari'], 0)
        self.assertEqual(data['status_penawaran'], 'aktif')
        item = Barang.objects.get(pk=data['id'])
        self.assertEqual(item.pemilik, self.owner)
        self.assertTrue(item.lokasi.is_pickup_snapshot)
        self.assertEqual(item.lokasi.owner, self.owner)
        self.assertEqual(item.lokasi.latitude, self.pickup.latitude)

    def test_create_validation_has_field_errors(self):
        self.client.force_login(self.owner)
        for changes, field in [
            ({'foto_utama': ''}, 'foto_utama'),
            ({'jenis_penawaran': 'sewa', 'tarif_per_hari': 0}, 'tarif_per_hari'),
            ({'kategori': 999}, 'kategori'),
            ({'pickup_location': ''}, 'pickup_location'),
            ({'pickup_latitude': '-6.36'}, 'pickup_location'),
            ({'pemilik': self.other.pk}, 'pemilik'),
        ]:
            with self.subTest(field=field, changes=changes):
                response = self.client.post(self.list_url, self.create_payload(**changes), format='multipart')
                self.assertEqual(response.status_code, 400)
                self.assertIn(field, response.json()['errors'])
        payload = self.create_payload()
        del payload['foto_utama']
        missing_photo = self.client.post(self.list_url, payload, format='multipart')
        self.assertIn('foto_utama', missing_photo.json()['errors'])
        self.assertEqual(Barang.objects.count(), 1)

    def test_invalid_image_format_and_size(self):
        self.client.force_login(self.owner)
        photo = generate_test_image()
        content = photo.read()
        for upload in (
            SimpleUploadedFile('foto.png', b'bukan gambar', content_type='image/png'),
            SimpleUploadedFile('foto.png', content + b'\x00' * (5 * 1024 * 1024), content_type='image/png'),
        ):
            with self.subTest(size=upload.size):
                response = self.client.post(
                    self.list_url, self.create_payload(foto_utama=upload), format='multipart',
                )
                self.assertEqual(response.status_code, 400)
                self.assertIn('foto_utama', response.json()['errors'])

    def test_rejects_pickup_owned_by_another_account_or_disabled(self):
        other_pickup = PickupLocation.objects.create(
            owner=self.other, label='Titik lain', address='Depok', latitude=-6.38, longitude=106.84,
        )
        self.client.force_login(self.owner)
        self.pickup.is_active = False
        self.pickup.save(update_fields=['is_active'])
        for pickup in (self.pickup, other_pickup):
            with self.subTest(pickup=pickup.pk):
                response = self.client.post(
                    self.list_url, self.create_payload(pickup_location=pickup.pk), format='multipart',
                )
                self.assertEqual(response.status_code, 400)
                self.assertIn('pickup_location', response.json()['errors'])

    def test_patch_preserves_missing_fields_and_validates_explicit_empty_values(self):
        self.client.force_login(self.owner)
        invalid = self.client.patch(self.detail_url, {'nama_barang': ''}, format='multipart')
        self.assertEqual(invalid.status_code, 400)
        self.assertIn('nama_barang', invalid.json()['errors'])
        response = self.client.patch(
            self.detail_url, {'nama_barang': 'Pulpen', 'status_penawaran': 'aktif'}, format='multipart',
        )
        self.assertEqual(response.status_code, 200, response.data)
        data = response.json()
        self.assertEqual(data['nama_barang'], 'Pulpen')
        self.assertEqual(data['status_penawaran'], 'aktif')
        self.assertEqual(data['deskripsi'], self.item.deskripsi)
        self.assertEqual(data['foto_utama'], self.item.foto_utama.url)
        self.assertEqual(data['lokasi'], self.item.lokasi_id)

    def test_patch_changes_pickup_and_photo_without_changing_saved_location(self):
        self.client.force_login(self.owner)
        response = self.client.patch(
            self.detail_url,
            {'pickup_location': self.pickup.pk, 'foto_utama': generate_test_image()},
            format='multipart',
        )
        self.assertEqual(response.status_code, 200, response.data)
        data = response.json()
        self.assertNotEqual(data['lokasi'], self.location.pk)
        self.assertNotEqual(data['foto_utama'], self.item.foto_utama.url)
        self.location.refresh_from_db()
        self.pickup.refresh_from_db()
        self.assertEqual(self.location.short_label, 'Pocin')
        self.assertEqual(self.pickup.label, 'Kos')
        self.assertEqual(Lokasi.objects.get(pk=data['lokasi']).latitude, self.pickup.latitude)

    def test_conflicts_follow_order_rules(self):
        self.client.force_login(self.owner)
        order = self.add_order(Pesanan.Status.DRAFT)
        detail = self.client.get(self.detail_url).json()
        self.assertTrue(detail['bisa_edit'])
        self.assertFalse(detail['bisa_hapus'])
        conflict = self.client.delete(self.detail_url)
        self.assertEqual(conflict.status_code, 409)
        self.assertEqual(conflict.json()['code'], 'ada_riwayat_pesanan')
        order.status = Pesanan.Status.CONFIRMED
        order.save(update_fields=['status'])
        self.assertFalse(self.client.get(self.detail_url).json()['bisa_edit'])
        conflict = self.client.patch(self.detail_url, {'nama_barang': 'Pulpen'}, format='multipart')
        self.assertEqual(conflict.status_code, 409)
        self.assertEqual(conflict.json()['code'], 'barang_terkunci')
        self.item.refresh_from_db()
        self.assertEqual(self.item.nama_barang, 'Alat tulis')

    def test_delete_without_history(self):
        self.client.force_login(self.owner)
        response = self.client.delete(self.detail_url)
        self.assertEqual(response.status_code, 204)
        self.assertEqual(response.content, b'')
        self.assertEqual(self.client.get(self.detail_url).status_code, 404)
        self.assertEqual(self.client.get(self.list_url).json(), [])

    def test_session_writes_require_csrf(self):
        client = APIClient(enforce_csrf_checks=True)
        client.force_login(self.owner)
        client.get(reverse('accounts:api_me'))
        self.assertEqual(client.post(self.list_url, {}, format='multipart').status_code, 403)
        self.assertEqual(client.patch(self.detail_url, {}, format='multipart').status_code, 403)
        self.assertEqual(client.delete(self.detail_url).status_code, 403)
        client.credentials(HTTP_X_CSRFTOKEN=client.cookies['csrftoken'].value)
        self.assertEqual(client.post(self.list_url, self.create_payload(), format='multipart').status_code, 201)
        self.assertEqual(client.patch(self.detail_url, {'nama_barang': 'Pulpen'}, format='multipart').status_code, 200)
        self.assertEqual(client.delete(self.detail_url).status_code, 204)


class KatalogBerandaTest(TestCase):
    def setUp(self):
        self.client = Client(SERVER_NAME='localhost')
        self.user = User.objects.create_user(username="katalog_user", password="password123")
        self.kat_buku = Category.objects.create(name="Buku")
        self.kat_elektronik = Category.objects.create(name="Elektronik")
        self.lokasi = Lokasi.objects.create(nama_area="Pocin", short_label="Pocin", patokan="Stasiun Pocin")

        # Barang 1: Buku - Gratis - dilihat 5
        self.b1 = Barang.objects.create(
            pemilik=self.user,
            nama_barang="Buku Kalkulus Purcel",
            foto_utama=generate_test_image(),
            deskripsi="Buku paket edisi 9.",
            kategori=self.kat_buku,
            jenis_penawaran="gratis",
            tarif_per_hari=0,
            lokasi=self.lokasi,
            dilihat_count=5
        )
        # Barang 2: Mouse Wireless - Sewa 15.000 - dilihat 20
        self.b2 = Barang.objects.create(
            pemilik=self.user,
            nama_barang="Mouse Logitech Wireless",
            foto_utama=generate_test_image(),
            deskripsi="Mouse ergonomis kondisi mulus.",
            kategori=self.kat_elektronik,
            jenis_penawaran="sewa",
            tarif_per_hari=15000,
            lokasi=self.lokasi,
            dilihat_count=20
        )
        # Barang 3: Proyektor Epson - Sewa 50.000 - dilihat 10
        self.b3 = Barang.objects.create(
            pemilik=self.user,
            nama_barang="Proyektor Epson HDMI",
            foto_utama=generate_test_image(),
            deskripsi="Proyektor terang untuk presentasi.",
            kategori=self.kat_elektronik,
            jenis_penawaran="sewa",
            tarif_per_hari=50000,
            lokasi=self.lokasi,
            dilihat_count=10
        )

    def test_home_status_code_and_render(self):
        response = self.client.get(reverse('home'))
        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, "home.html")
        self.assertEqual(len(response.context['barang_list']), 3)

    def test_home_search_query(self):
        response = self.client.get(reverse('home'), {'q': 'Logitech'})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.context['barang_list']), 1)
        self.assertEqual(response.context['barang_list'][0].pk, self.b2.pk)
        self.assertEqual(response.context['current_q'], 'Logitech')

    def test_home_filter_kategori(self):
        response = self.client.get(reverse('home'), {'kategori': self.kat_elektronik.pk})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.context['barang_list']), 2)
        self.assertEqual(response.context['current_kategori'], str(self.kat_elektronik.pk))

    def test_home_filter_price_type_and_range(self):
        # Filter sewa dengan harga 10.000 s.d 20.000
        response = self.client.get(reverse('home'), {
            'price_type': 'sewa',
            'min_price': '10000',
            'max_price': '20000',
        })
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.context['barang_list']), 1)
        self.assertEqual(response.context['barang_list'][0].pk, self.b2.pk)
        self.assertEqual(response.context['current_price_type'], 'sewa')
        self.assertEqual(response.context['current_min_price'], 10000)
        self.assertEqual(response.context['current_max_price'], 20000)
        # Check inputs value retained in HTML
        self.assertContains(response, 'value="10000"')
        self.assertContains(response, 'value="20000"')

    def test_home_sorting_harga_asc(self):
        response = self.client.get(reverse('home'), {'sort': 'harga_asc'})
        self.assertEqual(response.status_code, 200)
        items = list(response.context['barang_list'])
        self.assertEqual([item.pk for item in items], [self.b1.pk, self.b2.pk, self.b3.pk])

    def test_home_sorting_harga_desc(self):
        response = self.client.get(reverse('home'), {'sort': 'harga_desc'})
        self.assertEqual(response.status_code, 200)
        items = list(response.context['barang_list'])
        self.assertEqual([item.pk for item in items], [self.b3.pk, self.b2.pk, self.b1.pk])

    def test_home_sorting_nama_asc(self):
        response = self.client.get(reverse('home'), {'sort': 'nama_asc'})
        self.assertEqual(response.status_code, 200)
        items = list(response.context['barang_list'])
        self.assertEqual([item.pk for item in items], [self.b1.pk, self.b2.pk, self.b3.pk])

    def test_home_sorting_sering_dipinjam(self):
        response = self.client.get(reverse('home'), {'sort': 'sering_dipinjam'})
        self.assertEqual(response.status_code, 200)
        items = list(response.context['barang_list'])
        self.assertEqual([item.pk for item in items], [self.b2.pk, self.b3.pk, self.b1.pk])

    def test_home_combined_filters_preservation(self):
        response = self.client.get(reverse('home'), {
            'kategori': self.kat_elektronik.pk,
            'q': 'Proyektor',
            'price_type': 'sewa',
            'min_price': '30000',
            'max_price': '60000',
            'sort': 'harga_desc'
        })
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.context['barang_list']), 1)
        self.assertEqual(response.context['barang_list'][0].pk, self.b3.pk)
        self.assertEqual(response.context['current_q'], 'Proyektor')
        self.assertEqual(response.context['current_kategori'], str(self.kat_elektronik.pk))
        self.assertEqual(response.context['current_sort'], 'harga_desc')


class PublicCatalogAPITest(TestCase):
    url = '/barang/api/katalog/'
    fields = {'id', 'nama', 'deskripsi_ringkas', 'kategori', 'jenis_penawaran',
              'tarif_per_hari', 'foto_url', 'ketersediaan', 'area_penjemputan'}
    list_fields = fields | {'pemilik_nama_singkat'}

    def setUp(self):
        from django.core.cache import cache

        cache.clear()
        self.addCleanup(cache.clear)

    @classmethod
    def setUpTestData(cls):
        cls.owner = User.objects.create_user(username='catalog-owner')
        inactive = User.objects.create_user(username='inactive', is_active=False)
        cls.borrower = User.objects.create_user(username='borrower')
        cls.category = Category.objects.create(name='Kamera')
        location = Lokasi.objects.create(
            nama_area='Area Kukusan III (Kukusan, Beji)', short_label='Kukel', patokan='Seed landmark',
        )
        snapshot = Lokasi.objects.create(
            owner=cls.owner, is_pickup_snapshot=True, nama_area='Private pickup',
            short_label='Private label', patokan='Private landmark', full_address='Private address',
            latitude=Decimal('-6.123456'), longitude=Decimal('106.123456'),
        )

        def offer(name, **kwargs):
            return Barang.objects.create(**{
                'pemilik': cls.owner, 'nama_barang': name, 'foto_utama': 'barang/fotos/test.png',
                'deskripsi': 'Kondisi sangat baik. ' * 20, 'kategori': cls.category,
                'jenis_penawaran': 'sewa', 'tarif_per_hari': 15000, 'lokasi': location, **kwargs,
            })

        cls.rental = offer('Rental')
        cls.free = offer('Free', jenis_penawaran='gratis', lokasi=snapshot)
        Barang.objects.filter(pk=cls.free.pk).update(foto_utama='')
        cls.disabled = offer('Disabled', status_penawaran='nonaktif')
        cls.hidden = offer('Hidden', pemilik=inactive)

    def detail_url(self, pk):
        return f'{self.url}{pk}/'

    def test_public_fields_and_values_match_database(self):
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200)
        rows = response.json()['results']
        self.assertEqual({row['id'] for row in rows}, {self.free.pk, self.rental.pk})
        for row in rows:
            item = Barang.objects.get(pk=row['id'])
            self.assertEqual(set(row), self.list_fields)
            self.assertEqual(row['nama'], item.nama_barang)
            self.assertEqual(row['kategori'], {'id': self.category.pk, 'nama': self.category.name})
            self.assertEqual(row['jenis_penawaran'], item.jenis_penawaran)
            self.assertIs(type(row['tarif_per_hari']), int)
            self.assertEqual(row['tarif_per_hari'], item.tarif_per_hari)
            self.assertEqual(row['foto_url'], '/media/barang/fotos/test.png' if item.foto_utama else None)
            self.assertTrue(row['deskripsi_ringkas'].startswith('Kondisi sangat baik.'))
            self.assertLess(len(row['deskripsi_ringkas']), len(item.deskripsi))
            self.assertEqual(row['ketersediaan'], 'tersedia')
            self.assertEqual(row['area_penjemputan'], 'Kukel' if item.pk == self.rental.pk else None)
            detail = self.client.get(self.detail_url(item.pk))
            self.assertEqual(detail.status_code, 200)
            self.assertIsNone(row.pop('pemilik_nama_singkat'))
            expected_map = (
                {
                    'label': None,
                    'latitude': -6.123,
                    'longitude': 106.123,
                    'is_approximate': True,
                }
                if item.pk == self.free.pk
                else None
            )
            self.assertEqual(
                detail.json(),
                {
                    **row,
                    'deskripsi': item.deskripsi,
                    'pemilik_nama': None,
                    'pemilik': None,
                    'lokasi_peta': expected_map,
                },
            )

    def test_pickup_area_requires_exact_seed_pair_without_owner_or_snapshot(self):
        cases = [
            ('Area Kutek UI (Kukusan Teknik)', 'Kutek UI', {}, 'Kutek UI'),
            ('Area Barel UI (Bawah Rel Pocin)', 'Barel UI', {}, 'Barel UI'),
            ('Area Pocin (Pondok Cina)', 'Pocin', {}, 'Pocin'),
            ('Area Lingkungan Kampus UI Depok', 'Depok', {}, 'Depok'),
            ('Unknown legacy area', 'Unknown label', {}, None),
            ('Unknown legacy area', 'Kutek UI', {}, None),
            ('Area Kutek UI (Kukusan Teknik)', 'Pocin', {}, None),
            ('area Kutek UI (Kukusan Teknik)', 'Kutek UI', {}, None),
            ('Area Kutek UI (Kukusan Teknik)', 'Kutek UI ', {}, None),
            ('Area Kutek UI (Kukusan Teknik)', 'Kutek UI', {'owner': self.owner}, None),
            ('Area Kutek UI (Kukusan Teknik)', 'Kutek UI', {'is_pickup_snapshot': True}, None),
            ('Area Kutek UI (Kukusan Teknik)', 'Kutek UI',
             {'owner': self.owner, 'is_pickup_snapshot': True}, None),
        ]
        for name, label, flags, expected in cases:
            with self.subTest(name=name, label=label, flags=flags):
                location = Lokasi.objects.create(nama_area=name, short_label=label, **flags)
                Barang.objects.filter(pk=self.rental.pk).update(lokasi=location)
                rows = self.client.get(self.url).json()['results']
                row = next(row for row in rows if row['id'] == self.rental.pk)
                self.assertEqual(row['area_penjemputan'], expected)
                detail = self.client.get(self.detail_url(self.rental.pk)).json()
                self.assertIsNone(row.pop('pemilik_nama_singkat'))
                self.assertEqual(
                    detail,
                    {
                        **row,
                        'deskripsi': self.rental.deskripsi,
                        'pemilik_nama': None,
                        'pemilik': None,
                        'lokasi_peta': None,
                    },
                )

    def test_private_pickup_near_campus_has_no_public_label(self):
        Lokasi.objects.filter(pk=self.free.lokasi_id).update(
            latitude=Decimal('-6.359876'), longitude=Decimal('106.831234'),
        )
        listing = self.client.get(self.url)
        detail = self.client.get(self.detail_url(self.free.pk))
        row = next(row for row in listing.json()['results'] if row['id'] == self.free.pk)
        self.assertIsNone(row['area_penjemputan'])
        self.assertEqual(detail.json()['area_penjemputan'], row['area_penjemputan'])
        self.assertEqual(detail.json()['lokasi_peta']['label'], row['area_penjemputan'])
        self.assertNotIn('lokasi_peta', row)
        for response in (listing, detail):
            for private in ('Private label', 'Private pickup', 'Private address',
                            '-6.359876', '106.831234'):
                self.assertNotContains(response, private)

    def test_list_formats_only_the_eligible_sso_name_without_reputation_queries(self):
        self.owner.email = 'private@example.test'
        self.owner.first_name = 'Account fallback'
        self.owner.save(update_fields=['email', 'first_name'])
        profile = Profile.objects.create(
            user=self.owner, is_onboarded=True, npm='2506620210', phone='081234567890',
        )
        for name, onboarded, deactivated, expected in (
            ('Ayu', True, None, 'Ayu'),
            ('Ayu Putri', True, None, 'Ayu Putri'),
            ('  Ayu   Putri lestari Sari  ', True, None, 'Ayu Putri L. S.'),
            ('   ', True, None, None),
            ('Ayu Putri Lestari', False, None, None),
            ('Ayu Putri Lestari', True, timezone.now(), None),
        ):
            with self.subTest(name=name, onboarded=onboarded, deactivated=deactivated):
                Profile.objects.filter(pk=profile.pk).update(
                    full_name=name, is_onboarded=onboarded, deactivated_at=deactivated,
                )
                with patch('barang.serializers.get_reputation') as reputation:
                    guest = self.client.get(self.url)
                    reputation.assert_not_called()
                self.assertEqual(guest.status_code, 200)
                self.assertEqual([row['pemilik_nama_singkat'] for row in guest.json()['results']], [expected, expected])
                for value in (self.owner.username, self.owner.email, self.owner.first_name, profile.npm, profile.phone):
                    self.assertNotContains(guest, value)
                with self.subTest(session='signed in'):
                    client = Client()
                    client.force_login(self.borrower)
                    self.assertEqual(client.get(self.url).json(), guest.json())

    def test_public_payload_is_identical_for_guest_owner_and_borrower(self):
        urls = (self.url, self.detail_url(self.rental.pk), self.detail_url(self.free.pk))
        for url in urls:
            with self.subTest(url=url):
                guest = self.client.get(url)
                self.assertEqual(guest.status_code, 200)
                for value in ('Private pickup', 'Private label', 'Private landmark', 'Private address',
                              '-6.123456', '106.123456', 'Seed landmark'):
                    self.assertNotContains(guest, value)
                for account in (self.owner, self.borrower):
                    with self.subTest(account=account.username):
                        client = Client()
                        client.force_login(account)
                        signed_in = client.get(url)
                        self.assertEqual(signed_in.status_code, 200)
                        self.assertEqual(signed_in.json(), guest.json())

    def test_hidden_offers_excluded_even_for_owner(self):
        for signed_in in (False, True):
            if signed_in:
                self.client.force_login(self.owner)
            ids = [r['id'] for r in self.client.get(self.url).json()['results']]
            self.assertCountEqual(ids, [self.rental.pk, self.free.pk])
            for pk in [self.disabled.pk, self.hidden.pk, 999999]:
                self.assertEqual(self.client.get(self.detail_url(pk)).status_code, 404)

    def test_availability_matches_received_confirmed_orders_only(self):
        now = timezone.now()
        order = Pesanan.objects.create(
            pemilik=self.owner, peminjam=self.borrower, barang=self.rental,
            mulai=now, selesai=now + timedelta(days=1), durasi=1,
            nama_barang=self.rental.nama_barang, status=Pesanan.Status.CONFIRMED,
        )
        for status, received, expected in [
            (Pesanan.Status.CONFIRMED, None, 'tersedia'),
            (Pesanan.Status.CONFIRMED, now, 'sedang_dipinjam'),
            (Pesanan.Status.COMPLETED, now, 'tersedia'),
        ]:
            Pesanan.objects.filter(pk=order.pk).update(status=status, diterima_at=received)
            rows = self.client.get(self.url).json()['results']
            row = next(r for r in rows if r['id'] == self.rental.pk)
            self.assertEqual(row['ketersediaan'], expected)
            detail = self.client.get(self.detail_url(self.rental.pk)).json()
            self.assertEqual(detail['ketersediaan'], expected)
            self.assertEqual(self.rental.is_sedang_dipinjam, expected == 'sedang_dipinjam')

    def test_pagination_matches_home_and_bounds_query_count(self):
        for i in range(21):
            item = Barang.objects.get(pk=self.rental.pk)
            item.pk = None
            item.nama_barang = f'Kamera {i}'
            item.save()
        # Force ties, including across the page boundary.
        Barang.objects.update(created_at=timezone.now())
        web = self.client.get(reverse('home'))
        expected = [item.pk for item in web.context['barang_list']]
        self.assertEqual(expected, sorted(expected, reverse=True))
        with self.assertNumQueries(2):
            first = self.client.get(self.url).json()
        with self.assertNumQueries(1):
            detail = self.client.get(self.detail_url(self.rental.pk)).json()
        self.assertEqual(detail['area_penjemputan'], 'Kukel')
        self.assertEqual(set(first), {'count', 'next', 'previous', 'results'})
        self.assertEqual(first['count'], 23)
        self.assertIsNone(first['previous'])
        self.assertEqual(len(first['results']), 20)
        second = self.client.get(first['next']).json()
        self.assertEqual(self.client.get(second['previous']).json(), first)
        self.assertIsNone(second['next'])
        self.assertEqual([r['id'] for r in first['results'] + second['results']], expected)
        self.assertEqual(self.client.get(self.url, {'page': 3}).status_code, 404)

    def test_combined_filters_match_web_across_pages(self):
        other_category = Category.objects.create(name='Lensa')
        for i in range(23):
            item = Barang.objects.get(pk=self.rental.pk)
            item.pk = None
            item.nama_barang = f'Sewa {i}'
            item.save()
        Barang.objects.filter(pk=self.rental.pk).update(kategori=other_category)
        Barang.objects.update(created_at=timezone.now())
        newest = Barang.objects.latest('pk')
        Barang.objects.filter(pk=newest.pk).update(tarif_per_hari=20001)
        params = {
            'q': '  sangat baik  ', 'kategori': self.category.pk, 'price_type': 'sewa',
            'min_price': 15000, 'max_price': 15000, 'sort': 'harga_desc',
        }
        web = self.client.get(reverse('home'), params)
        expected = [item.pk for item in web.context['barang_list']]
        self.assertEqual(web.context['total_barang'], 22)
        self.assertEqual(expected, sorted(expected, reverse=True))
        with self.assertNumQueries(2):
            response = self.client.get(self.url, params)
        self.assertEqual(response['X-Catalog-Filters'], '1')
        first = response.json()
        self.assertEqual(first['count'], 22)
        self.assertEqual(len(first['results']), 20)
        second = self.client.get(first['next']).json()
        self.assertEqual(second['count'], 22)
        self.assertEqual([r['id'] for r in first['results'] + second['results']], expected)
        self.assertIsNone(second['next'])
        self.assertEqual(self.client.get(second['previous']).json(), first)
        self.assertEqual(self.client.get(self.url, {**params, 'page': 3}).status_code, 404)
        reset = self.client.get(self.url).json()
        self.assertEqual(reset['count'], 25)
        unfiltered = self.client.get(self.url, {'kategori': 'all'}).json()
        self.assertEqual(unfiltered['count'], reset['count'])
        self.assertEqual(unfiltered['results'], reset['results'])

    def test_valid_filters_and_sort_orders_match_web(self):
        Barang.objects.filter(pk=self.rental.pk).update(dilihat_count=50)
        cases = [
            ({'q': 'kamera'}, [self.free.pk, self.rental.pk]),
            ({'q': 'rent'}, [self.rental.pk]),
            ({'min_price': 0, 'max_price': 0}, [self.free.pk]),
            ({'price_type': 'gratis', 'min_price': 1}, []),
            ({'kategori': 2**63 - 1}, []),
            ({'max_price': 2**31 - 1}, [self.free.pk, self.rental.pk]),
            ({'sort': 'terbaru'}, [self.free.pk, self.rental.pk]),
            ({'sort': 'nama_asc'}, [self.free.pk, self.rental.pk]),
            ({'sort': 'nama_desc'}, [self.rental.pk, self.free.pk]),
            ({'sort': 'harga_asc'}, [self.free.pk, self.rental.pk]),
            ({'sort': 'harga_desc'}, [self.rental.pk, self.free.pk]),
            ({'sort': 'sering_dipinjam'}, [self.rental.pk, self.free.pk]),
        ]
        for params, expected in cases:
            with self.subTest(params=params):
                api = self.client.get(self.url, params).json()
                web = self.client.get(reverse('home'), params)
                self.assertEqual(api['count'], len(expected))
                self.assertEqual([r['id'] for r in api['results']], expected)
                self.assertEqual([item.pk for item in web.context['barang_list']], expected)

    def test_invalid_filters_have_field_errors_and_do_not_break_web(self):
        cases = [
            ({'q': 'x' * 201}, 'q'), ({'q': 'bad\x00text'}, 'q'),
            ({'kategori': 'bad'}, 'kategori'), ({'kategori': '0'}, 'kategori'),
            ({'kategori': str(2**63)}, 'kategori'), ({'kategori': '9' * 100}, 'kategori'),
            ({'price_type': 'lainnya'}, 'price_type'), ({'sort': 'invalid'}, 'sort'),
            ({'min_price': '-1'}, 'min_price'), ({'max_price': '1.2'}, 'max_price'),
            ({'max_price': str(2**31)}, 'max_price'), ({'min_price': '9' * 100}, 'min_price'),
            ({'min_price': '2', 'max_price': '0'}, 'max_price'),
        ]
        for params, field in cases:
            with self.subTest(params=params):
                response = self.client.get(self.url, params)
                self.assertEqual(response.status_code, 400)
                self.assertIsInstance(response.json()['errors'][field][0], str)
                self.assertEqual(self.client.get(reverse('home'), params).status_code, 200)
        for page in ('bad', '0', '2'):
            self.assertEqual(self.client.get(self.url, {'page': page}).status_code, 404)

    def test_public_category_options_are_bare_sorted_and_lightweight(self):
        first = Category.objects.create(name='Alat')
        last = Category.objects.create(name='Tripod')
        url = reverse('barang:api_katalog_kategori')
        with self.assertNumQueries(1):
            response = self.client.get(url)
        self.assertEqual(response.status_code, 200)
        rows = response.json()
        expected = Category.objects.order_by('name', 'pk').values_list('pk', 'name')
        self.assertEqual(rows, [{'id': pk, 'nama': name} for pk, name in expected])
        self.assertIn({'id': first.pk, 'nama': 'Alat'}, rows)
        self.assertIn({'id': last.pk, 'nama': 'Tripod'}, rows)
        self.assertEqual(self.client.get(reverse('barang:api_pilihan_barang')).status_code, 403)

    def test_detail_exposes_only_the_public_summary_for_guest_and_signed_in_users(self):
        self.owner.email = 'private@example.com'
        self.owner.save(update_fields=['email'])
        Profile.objects.create(
            user=self.owner, full_name='  Nama dari SSO  ', is_onboarded=True,
            npm='2506620210', phone='081234567890', accepted_privacy_at=timezone.now(),
            bio='Private bio', location='Private profile location', photo='profile_photos/private.jpg',
        )
        guest = self.client.get(self.detail_url(self.rental.pk))
        self.assertEqual(set(guest.json()), self.fields | {'deskripsi', 'pemilik_nama', 'pemilik', 'lokasi_peta'})
        self.assertIsNone(guest.json()['pemilik_nama'])
        self.assertEqual(guest.json()['pemilik'], {
            'nama': 'Nama dari SSO', 'foto_url': None, 'rating': None, 'jumlah_ulasan': 0,
        })
        for value in (self.owner.username, self.owner.email, '2506620210', '081234567890',
                      'Private bio', 'Private profile location', 'private.jpg'):
            self.assertNotContains(guest, value)
        for account in (self.owner, self.borrower):
            self.client.force_login(account)
            self.assertEqual(self.client.get(self.detail_url(self.rental.pk)).json(), guest.json())
        for row in self.client.get(self.url).json()['results']:
            self.assertEqual(set(row), self.list_fields)

    def test_detail_uses_generic_name_if_sso_name_is_blank(self):
        Profile.objects.create(user=self.owner, full_name='  ', is_onboarded=True, npm='2506620210')
        summary = self.client.get(self.detail_url(self.rental.pk)).json()['pemilik']
        self.assertEqual(summary['nama'], 'Pemilik barang')

    def test_detail_lokasi_peta_rounds_coordinates_and_preserves_privacy(self):
        seed_with_coords = Lokasi.objects.create(
            nama_area='Area Kutek UI (Kukusan Teknik)',
            short_label='Kutek UI',
            latitude=Decimal('-6.364789'),
            longitude=Decimal('106.824612'),
        )
        Barang.objects.filter(pk=self.rental.pk).update(lokasi=seed_with_coords)
        detail = self.client.get(self.detail_url(self.rental.pk))
        self.assertEqual(detail.status_code, 200)
        self.assertEqual(
            detail.json()['lokasi_peta'],
            {
                'label': 'Kutek UI',
                'latitude': -6.365,
                'longitude': 106.825,
                'is_approximate': True,
            },
        )
        self.assertNotContains(detail, '-6.364789')
        self.assertNotContains(detail, '106.824612')

    def test_detail_omits_summary_for_non_onboarded_or_deactivated_profile(self):
        profile = Profile.objects.create(user=self.owner, full_name='Nama dari SSO')
        url = self.detail_url(self.rental.pk)
        self.assertIsNone(self.client.get(url).json()['pemilik'])
        Profile.objects.filter(pk=profile.pk).update(is_onboarded=True, deactivated_at=timezone.now())
        self.assertIsNone(self.client.get(url).json()['pemilik'])

    def test_detail_returns_rounded_reputation_across_the_owners_items_without_review_text(self):
        Profile.objects.create(user=self.owner, is_onboarded=True)
        now = timezone.now()
        for item, rating in ((self.free, 5), (self.free, 4), (self.rental, 4), (self.rental, 4)):
            order = Pesanan.objects.create(
                pemilik=self.owner, peminjam=self.borrower, barang=item, nama_barang=item.nama_barang,
                mulai=now - timedelta(days=2), selesai=now - timedelta(days=1), durasi=1,
                status=Pesanan.Status.COMPLETED,
            )
            Ulasan.objects.create(
                pesanan=order, pemilik=self.owner, peminjam=self.borrower, barang=item,
                rating=rating, komentar='Private review text',
            )
        response = self.client.get(self.detail_url(self.rental.pk))
        self.assertNotContains(response, 'Private review text')
        self.assertEqual(response.json()['pemilik'], {
            'nama': 'Pemilik barang', 'foto_url': None, 'rating': 4.3, 'jumlah_ulasan': 4,
        })

    def test_detail_only_links_safe_same_origin_photo_after_opt_in(self):
        profile = Profile.objects.create(user=self.owner, is_onboarded=True, show_photo_in_public_catalog=True)
        url = self.detail_url(self.rental.pk)
        self.assertIsNone(self.client.get(url).json()['pemilik']['foto_url'])
        Profile.objects.filter(pk=profile.pk).update(photo='profile_photos/profile image.jpg')
        self.assertEqual(self.client.get(url).json()['pemilik']['foto_url'],
                         '/media/profile_photos/profile%20image.jpg')
        with override_settings(MEDIA_URL='https://storage.example.com/media/'):
            self.assertIsNone(self.client.get(url).json()['pemilik']['foto_url'])
        storage = Profile._meta.get_field('photo').storage
        for unsafe_url in ('//storage.example.com/avatar.jpg', '/\\storage.example.com/avatar.jpg',
                           '/%2fstorage.example.com/avatar.jpg', '/media/%2e%2e/other.jpg'):
            with self.subTest(url=unsafe_url), patch.object(storage, 'url', return_value=unsafe_url):
                self.assertIsNone(self.client.get(url).json()['pemilik']['foto_url'])
        Profile.objects.filter(pk=profile.pk).update(show_photo_in_public_catalog=False)
        self.assertIsNone(self.client.get(url).json()['pemilik']['foto_url'])

    def test_action_context_requires_session_and_does_not_cross_accounts(self):
        profile = Profile.objects.create(user=self.owner, is_onboarded=True)
        url = reverse('barang:api_katalog_aksi', args=[self.rental.pk])
        self.assertEqual(self.client.get(url).status_code, 403)
        path = reverse('accounts:profile_public', args=[profile.pk])
        self.client.force_login(self.owner)
        response = self.client.get(url, {'user': self.borrower.pk})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {
            'is_owner': True, 'can_open_schedule_preview': False, 'profile_path': path,
        })
        self.assertIn('private', response['Cache-Control'])
        self.assertIn('no-store', response['Cache-Control'])
        self.client.logout()
        self.assertEqual(self.client.get(url).status_code, 403)
        self.client.force_login(self.borrower)
        response = self.client.get(url, {'user': self.owner.pk})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {
            'is_owner': False, 'can_open_schedule_preview': True, 'profile_path': path,
        })
        for method in ('head', 'post', 'put', 'patch', 'delete'):
            self.assertEqual(getattr(self.client, method)(url).status_code, 405)
        self.rental.refresh_from_db()
        self.assertEqual(self.rental.dilihat_count, 0)
        self.assertFalse(Pesanan.objects.exists())

    def test_action_context_profile_path_requires_active_onboarded_profile(self):
        self.client.force_login(self.borrower)
        url = reverse('barang:api_katalog_aksi', args=[self.free.pk])
        before = self.client.get(url).json()
        self.assertEqual(before, {
            'is_owner': False, 'can_open_schedule_preview': True, 'profile_path': None,
        })
        profile = Profile.objects.create(user=self.owner, is_onboarded=False)
        self.assertEqual(self.client.get(url).json(), before)
        Profile.objects.filter(pk=profile.pk).update(is_onboarded=True, deactivated_at=timezone.now())
        self.assertEqual(self.client.get(url).json(), before)
        Profile.objects.filter(pk=profile.pk).update(deactivated_at=None)
        self.assertEqual(self.client.get(url).json()['profile_path'], reverse('accounts:profile_public', args=[profile.pk]))

    def test_action_context_tracks_current_item_visibility_and_availability(self):
        self.client.force_login(self.borrower)
        url = reverse('barang:api_katalog_aksi', args=[self.rental.pk])
        self.assertIs(self.client.get(url).json()['can_open_schedule_preview'], True)
        for pk in (self.disabled.pk, self.hidden.pk, 999999):
            hidden_url = reverse('barang:api_katalog_aksi', args=[pk])
            self.assertEqual(self.client.get(hidden_url).status_code, 404)
        now = timezone.now()
        order = Pesanan.objects.create(
            pemilik=self.owner, peminjam=self.borrower, barang=self.rental,
            mulai=now, selesai=now + timedelta(days=1), durasi=1,
            nama_barang=self.rental.nama_barang, status=Pesanan.Status.CONFIRMED,
        )
        self.assertIs(self.client.get(url).json()['can_open_schedule_preview'], True)
        Pesanan.objects.filter(pk=order.pk).update(diterima_at=now)
        self.assertIs(self.client.get(url).json()['can_open_schedule_preview'], False)
        Pesanan.objects.filter(pk=order.pk).update(status=Pesanan.Status.COMPLETED)
        self.assertIs(self.client.get(url).json()['can_open_schedule_preview'], True)
        Barang.objects.filter(pk=self.rental.pk).update(status_penawaran='nonaktif')
        self.assertEqual(self.client.get(url).status_code, 404)
        self.assertEqual(self.client.get(self.detail_url(self.rental.pk)).status_code, 404)
        Barang.objects.filter(pk=self.rental.pk).update(status_penawaran='aktif')
        User.objects.filter(pk=self.owner.pk).update(is_active=False)
        self.assertEqual(self.client.get(url).status_code, 404)
        self.assertEqual(self.client.get(self.detail_url(self.rental.pk)).status_code, 404)

    def test_public_endpoints_reject_writes(self):
        for signed_in in (False, True):
            if signed_in:
                self.client.force_login(self.owner)
            for url in (self.url, self.detail_url(self.rental.pk), reverse('barang:api_katalog_kategori')):
                for method in ('post', 'put', 'patch', 'delete'):
                    with self.subTest(signed_in=signed_in, url=url, method=method):
                        self.assertEqual(getattr(self.client, method)(url).status_code, 405)


class BorrowFlowIntegrationTest(TestCase):
    def setUp(self):
        self.owner = User.objects.create_user(username="owner_user", password="password123")
        self.borrower = User.objects.create_user(username="borrower_user", password="password123")
        self.kategori = Category.objects.create(name="Peralatan Belajar")
        self.lokasi = Lokasi.objects.create(
            nama_area="Perpustakaan Pusat UI",
            short_label="Perpusat UI",
            patokan="Lantai 1 dekat Starbucks"
        )
        self.barang = Barang.objects.create(
            pemilik=self.owner,
            nama_barang="Kalkulator Ilmiah Casio",
            foto_utama=generate_test_image(),
            deskripsi="Kalkulator scientific fx-991EX mulus.",
            kategori=self.kategori,
            jenis_penawaran="sewa",
            tarif_per_hari=15000,
            lokasi=self.lokasi,
            status_penawaran="aktif"
        )

    def test_detail_page_cta_anonymous_user(self):
        response = self.client.get(reverse('barang:detail', args=[self.barang.pk]))
        self.assertEqual(response.status_code, 200)
        login_url = reverse('accounts:login')
        self.assertContains(response, f'{login_url}?next=')
        self.assertContains(response, "Masuk dengan SSO UI untuk Pinjam")

    def test_detail_page_cta_for_owner(self):
        self.client.force_login(self.owner)
        response = self.client.get(reverse('barang:detail', args=[self.barang.pk]))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Ini adalah barang inventaris milikmu sendiri")
        self.assertContains(response, reverse('barang:edit', args=[self.barang.pk]))
        self.assertNotContains(response, 'onclick="openBorrowModal()"')

    def test_detail_page_cta_for_borrower(self):
        self.client.force_login(self.borrower)
        response = self.client.get(reverse('barang:detail', args=[self.barang.pk]))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'onclick="openBorrowModal()"')
        self.assertContains(response, "Sewa Barang Sekarang")
        self.assertContains(response, reverse('transaksi:buat', args=[self.barang.pk]))

    def test_detail_page_cta_for_inactive_item(self):
        self.barang.status_penawaran = "nonaktif"
        self.barang.save()
        self.client.force_login(self.borrower)
        response = self.client.get(reverse('barang:detail', args=[self.barang.pk]))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Barang Dinonaktifkan Sementara")
        self.assertNotContains(response, 'onclick="openBorrowModal()"')

    def test_checkout_create_view_rejects_owner(self):
        self.client.force_login(self.owner)
        response = self.client.get(reverse('transaksi:buat', args=[self.barang.pk]))
        self.assertRedirects(response, reverse('barang:detail', args=[self.barang.pk]))

    def test_checkout_create_view_allows_borrower(self):
        self.client.force_login(self.borrower)
        response = self.client.get(reverse('transaksi:buat', args=[self.barang.pk]))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Kalkulator Ilmiah Casio")


class Phase34BusinessRulesAndLenderTest(TestCase):
    def setUp(self):
        from accounts.models import Profile
        self.owner = User.objects.create_user(username="lender_user", password="password123")
        self.borrower = User.objects.create_user(username="renter_user", password="password123")
        
        owner_profile, _ = Profile.objects.get_or_create(user=self.owner)
        owner_profile.phone = "081298765432"
        owner_profile.save()
        
        borrower_profile, _ = Profile.objects.get_or_create(user=self.borrower)
        borrower_profile.phone = "081211112222"
        borrower_profile.save()

        self.kategori = Category.objects.create(name="Alat Musik Kost")
        self.lokasi = Lokasi.objects.create(
            nama_area="Kutek UI",
            short_label="Kutek",
            patokan="Dekat Gang Kober"
        )
        self.barang = Barang.objects.create(
            pemilik=self.owner,
            nama_barang="Gitar Akustik Yamaha",
            foto_utama=generate_test_image(),
            deskripsi="Gitar akustik senar nilon empuk.",
            kategori=self.kategori,
            jenis_penawaran="sewa",
            tarif_per_hari=20000,
            lokasi=self.lokasi,
            status_penawaran="aktif"
        )

    def test_dashboard_shows_pesanan_masuk_and_locked_status(self):
        now = timezone.now()
        Pesanan.objects.create(
            peminjam=self.borrower,
            barang=self.barang,
            pemilik=self.owner,
            mulai=now + timedelta(days=1),
            durasi=2,
            selesai=now + timedelta(days=3),
            tarif_per_hari=20000,
            total=40000,
            nama_barang=self.barang.nama_barang,
            lokasi_snapshot={"label": "Kutek", "alamat": "Kutek UI"},
            status=Pesanan.Status.CONFIRMED
        )

        self.client.force_login(self.owner)
        response = self.client.get(reverse('barang:dashboard'))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context['pesanan_masuk_count'], 1)
        self.assertContains(response, "Pesanan Masuk")
        self.assertContains(response, "Terkunci")
        self.assertNotContains(response, reverse('barang:edit', args=[self.barang.pk]))

    def test_edit_barang_rejected_when_transaksi_terkunci(self):
        now = timezone.now()
        Pesanan.objects.create(
            peminjam=self.borrower,
            barang=self.barang,
            pemilik=self.owner,
            mulai=now + timedelta(days=1),
            durasi=2,
            selesai=now + timedelta(days=3),
            tarif_per_hari=20000,
            total=40000,
            nama_barang=self.barang.nama_barang,
            status=Pesanan.Status.CONFIRMED
        )

        self.client.force_login(self.owner)
        response = self.client.get(reverse('barang:edit', args=[self.barang.pk]))
        self.assertRedirects(response, reverse('barang:dashboard'))

        post_response = self.client.post(reverse('barang:edit', args=[self.barang.pk]), {
            'nama_barang': 'Gitar Berubah',
            'deskripsi': 'Gitar akustik senar nilon empuk.',
            'jenis_penawaran': 'sewa',
            'tarif_per_hari': 25000,
            'kategori': self.kategori.pk,
            'status_penawaran': 'aktif',
            'pickup_point_choice': 'saved_1'
        })
        self.assertRedirects(post_response, reverse('barang:dashboard'))

    def test_hapus_barang_rejected_when_not_can_be_deleted(self):
        now = timezone.now()
        Pesanan.objects.create(
            peminjam=self.borrower,
            barang=self.barang,
            pemilik=self.owner,
            mulai=now + timedelta(days=1),
            durasi=2,
            selesai=now + timedelta(days=3),
            tarif_per_hari=20000,
            total=40000,
            nama_barang=self.barang.nama_barang,
            status=Pesanan.Status.CONFIRMED
        )

        self.client.force_login(self.owner)
        response = self.client.post(reverse('barang:hapus', args=[self.barang.pk]))
        self.assertRedirects(response, reverse('barang:dashboard'))
        self.assertTrue(Barang.objects.filter(pk=self.barang.pk).exists())

    def test_hapus_barang_ajax_rejected_when_not_can_be_deleted(self):
        now = timezone.now()
        Pesanan.objects.create(
            peminjam=self.borrower,
            barang=self.barang,
            pemilik=self.owner,
            mulai=now + timedelta(days=1),
            durasi=2,
            selesai=now + timedelta(days=3),
            tarif_per_hari=20000,
            total=40000,
            nama_barang=self.barang.nama_barang,
            status=Pesanan.Status.CONFIRMED
        )

        self.client.force_login(self.owner)
        response = self.client.post(
            reverse('barang:hapus_ajax', args=[self.barang.pk]),
            HTTP_X_REQUESTED_WITH='XMLHttpRequest'
        )
        self.assertEqual(response.status_code, 400)
        self.assertTrue(Barang.objects.filter(pk=self.barang.pk).exists())

    def test_whatsapp_coordination_in_transaksi_detail(self):
        now = timezone.now()
        order = Pesanan.objects.create(
            peminjam=self.borrower,
            barang=self.barang,
            pemilik=self.owner,
            mulai=now + timedelta(days=1),
            durasi=2,
            selesai=now + timedelta(days=3),
            tarif_per_hari=20000,
            total=40000,
            nama_barang=self.barang.nama_barang,
            lokasi_snapshot={"label": "Kutek", "alamat": "Kutek UI"},
            status=Pesanan.Status.CONFIRMED
        )

        # Borrower sees WhatsApp button to owner
        self.client.force_login(self.borrower)
        borrower_resp = self.client.get(reverse('transaksi:detail', args=[order.pk]))
        self.assertEqual(borrower_resp.status_code, 200)
        self.assertContains(borrower_resp, "Hubungi pemilik via WhatsApp")
        self.assertContains(borrower_resp, "6281298765432")

        # Owner sees WhatsApp button to borrower
        self.client.force_login(self.owner)
        owner_resp = self.client.get(reverse('transaksi:detail', args=[order.pk]))
        self.assertEqual(owner_resp.status_code, 200)
        self.assertContains(owner_resp, "Hubungi peminjam via WhatsApp")
        self.assertContains(owner_resp, "6281211112222")


class Phase56ReturnAndReviewTest(TestCase):
    def setUp(self):
        from accounts.models import Profile
        self.owner = User.objects.create_user(username="owner_user", password="password123")
        self.borrower = User.objects.create_user(username="renter_user", password="password123")
        self.third_party = User.objects.create_user(username="other_user", password="password123")

        self.owner_profile, _ = Profile.objects.get_or_create(user=self.owner)
        self.owner_profile.full_name = "Fauzan Owner"
        self.owner_profile.phone = "081298765432"
        self.owner_profile.is_onboarded = True
        self.owner_profile.save()

        self.borrower_profile, _ = Profile.objects.get_or_create(user=self.borrower)
        self.borrower_profile.full_name = "Budi Borrower"
        self.borrower_profile.phone = "081211112222"
        self.borrower_profile.is_onboarded = True
        self.borrower_profile.save()

        self.kategori = Category.objects.create(name="Perlengkapan Belajar")
        self.lokasi = Lokasi.objects.create(
            nama_area="Kutek UI",
            short_label="Kutek",
            patokan="Kutek Dekat Indomaret"
        )
        self.barang = Barang.objects.create(
            pemilik=self.owner,
            nama_barang="Kalkulator Saintifik Casio",
            foto_utama=generate_test_image(),
            deskripsi="Kalkulator saintifik FX-991EX mulus.",
            kategori=self.kategori,
            jenis_penawaran="sewa",
            tarif_per_hari=15000,
            lokasi=self.lokasi,
            status_penawaran="aktif"
        )
        now = timezone.now()
        self.order = Pesanan.objects.create(
            peminjam=self.borrower,
            barang=self.barang,
            pemilik=self.owner,
            mulai=now - timedelta(days=1),
            durasi=2,
            selesai=now + timedelta(days=1),
            tarif_per_hari=15000,
            total=30000,
            nama_barang=self.barang.nama_barang,
            lokasi_snapshot={"label": "Kutek", "alamat": "Kutek Dekat Indomaret"},
            status=Pesanan.Status.CONFIRMED,
            diterima_at=now - timedelta(days=1),
        )

    def test_owner_can_complete_confirmed_order(self):
        # Initial state: barang sedang dipinjam
        self.assertTrue(self.barang.is_sedang_dipinjam)

        self.client.force_login(self.owner)
        response = self.client.post(reverse('transaksi:selesaikan', args=[self.order.pk]))
        self.assertRedirects(response, reverse('transaksi:detail', args=[self.order.pk]))

        self.order.refresh_from_db()
        self.assertEqual(self.order.status, Pesanan.Status.COMPLETED)
        # Barang is now available again
        self.assertFalse(self.barang.is_sedang_dipinjam)

    def test_non_owner_cannot_complete_order(self):
        self.client.force_login(self.borrower)
        response = self.client.post(reverse('transaksi:selesaikan', args=[self.order.pk]))
        self.assertRedirects(response, reverse('transaksi:detail', args=[self.order.pk]))

        self.order.refresh_from_db()
        self.assertEqual(self.order.status, Pesanan.Status.CONFIRMED)

    def test_borrower_can_submit_review_on_completed_order(self):
        # Complete order first
        self.order.status = Pesanan.Status.COMPLETED
        self.order.save()

        self.client.force_login(self.borrower)
        get_resp = self.client.get(reverse('transaksi:beri_ulasan', args=[self.order.pk]))
        self.assertEqual(get_resp.status_code, 200)

        post_resp = self.client.post(reverse('transaksi:beri_ulasan', args=[self.order.pk]), {
            'rating': 5,
            'komentar': 'Kalkulator sangat bagus, baterai awet, pemilik sangat ramah!'
        })
        self.assertRedirects(post_resp, reverse('transaksi:detail', args=[self.order.pk]))

        ulasan = Ulasan.objects.get(pesanan=self.order)
        self.assertEqual(ulasan.rating, 5)
        self.assertEqual(ulasan.komentar, 'Kalkulator sangat bagus, baterai awet, pemilik sangat ramah!')
        self.assertEqual(ulasan.peminjam, self.borrower)
        self.assertEqual(ulasan.pemilik, self.owner)
        self.assertEqual(ulasan.barang, self.barang)

    def test_duplicate_review_is_prevented(self):
        self.order.status = Pesanan.Status.COMPLETED
        self.order.save()

        Ulasan.objects.create(
            pesanan=self.order,
            peminjam=self.borrower,
            pemilik=self.owner,
            barang=self.barang,
            rating=5,
            komentar="Review pertama."
        )

        self.client.force_login(self.borrower)
        response = self.client.post(reverse('transaksi:beri_ulasan', args=[self.order.pk]), {
            'rating': 4,
            'komentar': 'Mencoba review kedua.'
        })
        self.assertRedirects(response, reverse('transaksi:detail', args=[self.order.pk]))
        self.assertEqual(Ulasan.objects.filter(pesanan=self.order).count(), 1)

    def test_non_borrower_cannot_review(self):
        self.order.status = Pesanan.Status.COMPLETED
        self.order.save()

        self.client.force_login(self.third_party)
        response = self.client.get(reverse('transaksi:beri_ulasan', args=[self.order.pk]))
        self.assertRedirects(response, reverse('transaksi:detail', args=[self.order.pk]), target_status_code=404)

    def test_cannot_review_uncompleted_order(self):
        # Order is still CONFIRMED
        self.client.force_login(self.borrower)
        response = self.client.get(reverse('transaksi:beri_ulasan', args=[self.order.pk]))
        self.assertRedirects(response, reverse('transaksi:detail', args=[self.order.pk]))

    def test_public_profile_displays_reputation_and_reviews(self):
        self.order.status = Pesanan.Status.COMPLETED
        self.order.save()

        Ulasan.objects.create(
            pesanan=self.order,
            peminjam=self.borrower,
            pemilik=self.owner,
            barang=self.barang,
            rating=5,
            komentar="Pemilik sangat ramah dan barang terawat prima!"
        )

        self.client.force_login(self.borrower)
        response = self.client.get(reverse('accounts:profile_public', args=[self.owner_profile.pk]))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "5.0")
        self.assertContains(response, "Pemilik sangat ramah dan barang terawat prima!")
        self.assertContains(response, "Kalkulator Saintifik Casio")

    def test_detail_barang_contains_profile_link(self):
        response = self.client.get(reverse('barang:detail', args=[self.barang.pk]))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Lihat Profil")
        self.assertContains(response, reverse('accounts:profile_public', args=[self.owner_profile.pk]))


class DatabaseMediaStorageTest(TestCase):
    def test_saves_serves_and_deletes_uploaded_media_from_database(self):
        from django.core.files.base import ContentFile
        from .storage import DatabaseMediaStorage

        storage = DatabaseMediaStorage()
        payload = b'\x89PNG\r\n\x1a\nfake-image-bytes'
        saved_name = storage.save('barang/fotos/2026/12/sample.png', ContentFile(payload))

        self.assertEqual(saved_name, 'barang/fotos/2026/12/sample.png')
        self.assertTrue(storage.exists(saved_name))
        self.assertEqual(storage.size(saved_name), len(payload))
        self.assertEqual(storage.url(saved_name), '/media/barang/fotos/2026/12/sample.png')

        with storage.open(saved_name, 'rb') as stored_file:
            self.assertEqual(stored_file.read(), payload)

        response = self.client.get(storage.url(saved_name))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.content, payload)
        self.assertEqual(response['Content-Type'], 'image/png')
        self.assertEqual(response['X-Content-Type-Options'], 'nosniff')

        storage.delete(saved_name)
        self.assertFalse(storage.exists(saved_name))
        self.assertEqual(self.client.get(storage.url(saved_name)).status_code, 404)


class BarangAdminDeleteTest(TestCase):
    def test_superuser_can_delete_barang_with_protected_orders_and_payments(self):
        from transaksi.models import Pembayaran

        superuser = User.objects.create_superuser(
            username='admin-test', email='admin@ui.ac.id', password='password123'
        )
        owner = User.objects.create_user(username='owner-adm', password='password123')
        borrower = User.objects.create_user(username='borrower-adm', password='password123')
        cat = Category.objects.create(name='Admin Test Cat')
        loc = Lokasi.objects.create(nama_area='Area UI', short_label='UI', patokan='Depan')
        item = Barang.objects.create(
            pemilik=owner,
            nama_barang='Barang Uji Admin',
            foto_utama='barang/fotos/test.png',
            deskripsi='Kondisi baik',
            kategori=cat,
            jenis_penawaran='sewa',
            tarif_per_hari=10000,
            lokasi=loc,
        )
        now = timezone.now()
        order = Pesanan.objects.create(
            pemilik=owner,
            peminjam=borrower,
            barang=item,
            mulai=now,
            selesai=now + timedelta(days=1),
            durasi=1,
            nama_barang=item.nama_barang,
            total=10000,
            status=Pesanan.Status.CONFIRMED,
        )
        Pembayaran.objects.create(pesanan=order, jumlah=10000, status='settlement')

        # Regular user protection still holds.
        self.assertFalse(item.can_be_deleted())

        # Superuser in Django Admin can view confirmation and delete cleanly.
        self.client.force_login(superuser)
        delete_url = reverse('admin:barang_barang_delete', args=[item.pk])
        confirm_page = self.client.get(delete_url)
        self.assertEqual(confirm_page.status_code, 200)
        self.assertNotContains(confirm_page, 'protected related objects')

        response = self.client.post(delete_url, {'post': 'yes'})
        self.assertEqual(response.status_code, 302)
        self.assertFalse(Barang.objects.filter(pk=item.pk).exists())
        self.assertFalse(Pesanan.objects.filter(pk=order.pk).exists())
        self.assertFalse(Pembayaran.objects.filter(pesanan_id=order.pk).exists())

