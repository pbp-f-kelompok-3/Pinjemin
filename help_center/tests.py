from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from django.utils.html import strip_tags

from accounts.models import Profile

from .models import HelpCenterSetting, normalize_wa_number

User = get_user_model()


class HelpCenterTests(TestCase):
    def test_halaman_bantuan_untuk_anonim(self):
        resp = self.client.get(reverse("help_center:help"))
        self.assertEqual(resp.status_code, 200)
        self.assertTemplateUsed(resp, "help_center/help.html")
        self.assertContains(resp, "Pusat Bantuan")

    def test_halaman_bantuan_memuat_tiga_bagian(self):
        resp = self.client.get(reverse("help_center:help"))
        for judul in ("Tutorial", "Kebijakan Privasi", "FAQ"):
            self.assertContains(resp, judul)

    def test_halaman_bantuan_untuk_user_login(self):
        user = User.objects.create_user(username="rois", password="x")
        Profile.objects.create(user=user, npm="2506620210", full_name="Roisul Umam", is_onboarded=True)
        self.client.force_login(user)
        resp = self.client.get(reverse("help_center:help"))
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, "Akun saya")  # navbar user login menampilkan link akun

    def test_tutorial_follows_the_real_order_flow(self):
        resp = self.client.get(reverse("help_center:help"))
        for step in ("Ajukan pesanan", "30 menit", "Barang sudah diterima", "Pesanan Masuk",
                     "Konfirmasi Barang Dikembalikan"):
            self.assertContains(resp, step)

    def test_no_features_that_do_not_exist(self):
        resp = self.client.get(reverse("help_center:help"))
        self.assertEqual(resp.status_code, 200)
        text = strip_tags(resp.content.decode(resp.charset))
        for fake in ("QR", "Escrow", "asuransi", "dana jaminan", "Revisi V2.3", "Online"):
            self.assertNotIn(fake, text)

    def test_privacy_policy_explains_guest_catalog_visibility_and_photo_opt_in(self):
        resp = self.client.get(reverse("help_center:help"))
        self.assertContains(resp, "nama SSO UI pemilik, rating, dan jumlah ulasan")
        self.assertContains(resp, "pengunjung yang belum login")
        self.assertContains(resp, "jika pemilik mengaktifkan pilihan itu di Edit Profil")
        self.assertContains(resp, "Pilihan ini nonaktif secara default")

    def test_privacy_policy_shows_when_it_was_last_updated(self):
        resp = self.client.get(reverse("help_center:help"))
        self.assertContains(
            resp, '<p class="hc-updated">Terakhir diperbarui <time datetime="2026-12-07">7 Desember 2026</time></p>',
            html=True,
        )


class HelpCenterWhatsAppTests(TestCase):
    def test_tombol_wa_tersembunyi_kalau_nomor_belum_diatur(self):
        resp = self.client.get(reverse("help_center:help"))
        self.assertNotContains(resp, "wa.me")
        self.assertNotContains(resp, "Ada masalah dengan transaksi?")

    def test_tombol_wa_muncul_dengan_nomor_dari_pengaturan(self):
        setting = HelpCenterSetting.load()
        setting.whatsapp_number = "0812-3456-7890"
        setting.save()
        resp = self.client.get(reverse("help_center:help"))
        self.assertContains(resp, "https://wa.me/6281234567890?text=")
        self.assertContains(resp, "Ada masalah dengan transaksi?")
        self.assertContains(resp, "Lewat WhatsApp")
        self.assertContains(resp, "Mulai chat")

    def test_tombol_wa_hilang_kalau_dimatikan(self):
        setting = HelpCenterSetting.load()
        setting.whatsapp_number = "6281234567890"
        setting.is_active = False
        setting.save()
        resp = self.client.get(reverse("help_center:help"))
        self.assertNotContains(resp, "wa.me")

    def test_normalisasi_nomor(self):
        for raw in ("081234567890", "+62 812-3456-7890", "6281234567890", "81234567890"):
            self.assertEqual(normalize_wa_number(raw), "6281234567890")

    def test_pengaturan_singleton(self):
        HelpCenterSetting.load()
        HelpCenterSetting().save()
        self.assertEqual(HelpCenterSetting.objects.count(), 1)


class HelpCenterContactApiTests(TestCase):
    def setUp(self):
        self.url = reverse("help_center:api_contact")

    def save_setting(self, number, is_active=True):
        setting = HelpCenterSetting.load()
        setting.whatsapp_number = number
        setting.is_active = is_active
        setting.save()

    def test_url_is_null_before_admin_sets_a_number(self):
        resp = self.client.get(self.url)
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.json(), {"status": True, "whatsapp_url": None})

    def test_returns_link_from_admin_setting_without_login(self):
        self.save_setting("0812-3456-7890")
        url = self.client.get(self.url).json()["whatsapp_url"]
        self.assertTrue(url.startswith("https://wa.me/6281234567890?text="))

    def test_url_is_null_when_button_turned_off(self):
        self.save_setting("6281234567890", is_active=False)
        self.assertIsNone(self.client.get(self.url).json()["whatsapp_url"])

    def test_only_get_is_allowed(self):
        resp = self.client.post(self.url)
        self.assertEqual(resp.status_code, 405)
        self.assertFalse(resp.json()["status"])