import io
import shutil
import tempfile
import xml.etree.ElementTree as ET
from unittest import mock

import requests
from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import Client, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone
from PIL import Image

from accounts.api_views import ALREADY_ONBOARDED_MESSAGE, CSRF_FAILED_MESSAGE, SESSION_EXPIRED_MESSAGE
from accounts.models import Profile
from accounts.services import DEACTIVATE_BLOCKED_MESSAGE, DEACTIVATE_CONFIRM_MESSAGE, DEACTIVATED_MESSAGE
from accounts.test import make_order
from transaksi.models import Pesanan

User = get_user_model()

SSO_RESULT = {
    "username": "rois",
    "attributes": {"nama": "Roisul Umam", "npm": "2506620210", "kd_org": "01.00.12.01"},
}


def make_user(username="rois", npm="2506620210", onboarded=True, **profile_kwargs):
    user = User.objects.create_user(username=username, password="x")
    profile = Profile.objects.create(
        user=user, npm=npm, full_name="Roisul Umam", is_onboarded=onboarded, **profile_kwargs
    )
    return user, profile


def image_upload(name="foto.png", image_format="PNG"):
    buffer = io.BytesIO()
    Image.new("RGB", (2, 2), "yellow").save(buffer, image_format)
    return SimpleUploadedFile(name, buffer.getvalue(), content_type=f"image/{image_format.lower()}")


class SsoStartApiTests(TestCase):
    def test_returns_login_url_with_mobile_callback_and_sets_csrf_cookie(self):
        resp = self.client.get(reverse("accounts:api_sso_start"))
        self.assertEqual(resp.status_code, 200)
        data = resp.json()
        self.assertTrue(data["status"])
        self.assertTrue(data["login_url"].startswith("https://sso.ui.ac.id/cas2/login?service="))
        self.assertIn("%2Fakun%2Fapi%2Fsso%2Fcallback%2F", data["login_url"])
        self.assertIn("csrftoken", resp.cookies)

    def test_post_not_allowed(self):
        self.assertEqual(self.client.post(reverse("accounts:api_sso_start")).status_code, 405)


class SsoCallbackLandingTests(TestCase):
    def test_landing_never_validates_ticket(self):
        with mock.patch("accounts.api_views.validate_ticket") as validate:
            resp = self.client.get(reverse("accounts:api_sso_callback"), {"ticket": "ST-1"})
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, "Kembali ke aplikasi Pinjemin")
        validate.assert_not_called()
        self.assertNotIn("_auth_user_id", self.client.session)


class SsoExchangeApiTests(TestCase):
    def setUp(self):
        self.url = reverse("accounts:api_sso_exchange")

    def exchange(self, ticket="ST-1"):
        return self.client.post(self.url, {"ticket": ticket})

    def assert_error(self, resp, status, fragment):
        self.assertEqual(resp.status_code, status)
        self.assertFalse(resp.json()["status"])
        self.assertIn(fragment, resp.json()["message"])
        self.assertNotIn("_auth_user_id", self.client.session)

    def test_missing_ticket(self):
        self.assert_error(self.exchange(ticket=""), 400, "Ticket SSO tidak ada")

    def test_get_not_allowed(self):
        self.assertEqual(self.client.get(self.url).status_code, 405)

    def test_http_400_from_sso(self):
        error = requests.HTTPError(response=mock.Mock(status_code=400))
        with mock.patch("accounts.api_views.validate_ticket", side_effect=error):
            self.assert_error(self.exchange(), 502, "menolak")

    def test_http_500_from_sso(self):
        error = requests.HTTPError(response=mock.Mock(status_code=500))
        with mock.patch("accounts.api_views.validate_ticket", side_effect=error):
            self.assert_error(self.exchange(), 502, "sedang bermasalah")

    def test_http_error_without_response(self):
        with mock.patch("accounts.api_views.validate_ticket", side_effect=requests.HTTPError()):
            self.assert_error(self.exchange(), 502, "sedang bermasalah")

    def test_connection_error(self):
        with mock.patch("accounts.api_views.validate_ticket", side_effect=requests.ConnectionError()):
            self.assert_error(self.exchange(), 502, "sedang bermasalah")

    def test_broken_xml(self):
        with mock.patch("accounts.api_views.validate_ticket", side_effect=ET.ParseError("bad")):
            self.assert_error(self.exchange(), 502, "sedang bermasalah")

    def test_invalid_ticket(self):
        with mock.patch("accounts.api_views.validate_ticket", return_value=None):
            self.assert_error(self.exchange(), 401, "Validasi SSO gagal")

    def test_non_student_rejected(self):
        result = {"username": "dosen", "attributes": {"nama": "Dosen", "peran_user": "staff"}}
        with mock.patch("accounts.api_views.validate_ticket", return_value=result):
            self.assert_error(self.exchange(), 403, "mahasiswa")
        self.assertFalse(User.objects.filter(username="dosen").exists())

    def test_first_login_creates_account(self):
        with mock.patch("accounts.api_views.validate_ticket", return_value=SSO_RESULT) as validate:
            resp = self.exchange()
        self.assertEqual(resp.status_code, 200)
        data = resp.json()
        self.assertTrue(data["status"])
        self.assertFalse(data["reactivated"])
        self.assertEqual(data["profile"]["npm"], "2506620210")
        self.assertEqual(data["profile"]["mode"], "renter")
        self.assertFalse(data["profile"]["is_onboarded"])
        # The ticket must be validated against the same callback URL used in sso_start
        self.assertTrue(validate.call_args.args[1].endswith("/akun/api/sso/callback/"))
        user = User.objects.get(username="rois")
        self.assertFalse(user.has_usable_password())
        self.assertEqual(int(self.client.session["_auth_user_id"]), user.pk)
        self.assertIn("csrftoken", resp.cookies)

    def test_existing_user_keeps_own_data(self):
        make_user(phone="08123456789", bio="Halo")
        with mock.patch("accounts.api_views.validate_ticket", return_value=SSO_RESULT):
            profile = self.exchange().json()["profile"]
        self.assertTrue(profile["is_onboarded"])
        self.assertEqual(profile["phone"], "08123456789")
        self.assertEqual(profile["bio"], "Halo")

    def test_self_deactivated_account_is_reactivated(self):
        user, _ = make_user(deactivated_at=timezone.now())
        user.is_active = False
        user.save()
        with mock.patch("accounts.api_views.validate_ticket", return_value=SSO_RESULT):
            resp = self.exchange()
        self.assertEqual(resp.status_code, 200)
        self.assertTrue(resp.json()["reactivated"])
        user.refresh_from_db()
        self.assertTrue(user.is_active)
        self.assertIsNone(user.profile.deactivated_at)

    def test_admin_blocked_account_stays_blocked(self):
        user, _ = make_user()
        user.is_active = False
        user.save()
        with mock.patch("accounts.api_views.validate_ticket", return_value=SSO_RESULT):
            self.assert_error(self.exchange(), 403, "tidak dapat digunakan")

    def test_csrf_is_enforced(self):
        client = Client(enforce_csrf_checks=True)
        with mock.patch("accounts.api_views.validate_ticket", return_value=SSO_RESULT):
            no_token = client.post(self.url, {"ticket": "ST-1"})
            self.assertEqual(no_token.status_code, 403)
            # The app gets JSON it can show, not Django's HTML CSRF page
            self.assertEqual(no_token.json()["message"], CSRF_FAILED_MESSAGE)
            self.assertNotIn("_auth_user_id", client.session)

            client.get(reverse("accounts:api_sso_start"))
            token = client.cookies["csrftoken"].value
            with_token = client.post(self.url, {"ticket": "ST-1"}, HTTP_X_CSRFTOKEN=token)
        self.assertEqual(with_token.status_code, 200)

    def test_accepts_json_body(self):
        with mock.patch("accounts.api_views.validate_ticket", return_value=SSO_RESULT):
            resp = self.client.post(self.url, {"ticket": "ST-1"}, content_type="application/json")
        self.assertEqual(resp.status_code, 200)

    def test_wrong_method_answers_json(self):
        resp = self.client.get(self.url)
        self.assertFalse(resp.json()["status"])
        self.assertIn("GET", resp.json()["message"])


class MeApiTests(TestCase):
    def test_anonymous_gets_401_json(self):
        resp = self.client.get(reverse("accounts:api_me"))
        self.assertEqual(resp.status_code, 401)
        self.assertEqual(resp.json(), {"status": False, "message": SESSION_EXPIRED_MESSAGE})

    def test_response_is_not_cached(self):
        user, _ = make_user()
        self.client.force_login(user)
        resp = self.client.get(reverse("accounts:api_me"))
        self.assertIn("no-cache", resp["Cache-Control"])

    def test_returns_profile_and_sets_csrf_cookie(self):
        user, _ = make_user(phone="08123456789", mode=Profile.Mode.SELLER)
        self.client.force_login(user)
        resp = self.client.get(reverse("accounts:api_me"))
        self.assertEqual(resp.status_code, 200)
        profile = resp.json()["profile"]
        self.assertEqual(profile["username"], "rois")
        self.assertEqual(profile["mode_label"], "Minjemin")
        self.assertTrue(profile["is_seller"])
        self.assertEqual(profile["angkatan"], 2025)
        self.assertIsNone(profile["photo_url"])
        self.assertEqual(profile["completeness"]["percent"], 25)
        self.assertEqual(profile["completeness"]["checks"][1], {"label": "Nomor WhatsApp", "done": True})
        self.assertIn("csrftoken", resp.cookies)

    def test_catalog_photo_choice_through_multipart_edit_is_session_csrf_protected(self):
        user, profile = make_user()
        _, other_profile = make_user(username="other", npm="2506620211")
        client = Client(enforce_csrf_checks=True)
        me_url = reverse("accounts:api_me")
        edit_url = reverse("accounts:profile_edit")
        field = "show_photo_in_public_catalog"
        payload = {"phone": "08123456789", field: "true", "user": other_profile.user_id}

        response = self.client.post(edit_url, payload)
        self.assertEqual(response.status_code, 302)
        self.assertIn(reverse("accounts:login"), response["Location"])
        client.force_login(user)
        response = client.get(me_url)
        self.assertIs(response.json()["profile"][field], False)
        headers = {"HTTP_X_CSRFTOKEN": response.cookies["csrftoken"].value}
        self.assertEqual(client.post(edit_url, payload).status_code, 403)
        profile.refresh_from_db()
        self.assertFalse(profile.show_photo_in_public_catalog)
        self.assertEqual(client.post(edit_url, payload, **headers).status_code, 302)
        self.assertIs(client.get(me_url).json()["profile"][field], True)
        other_profile.refresh_from_db()
        self.assertFalse(other_profile.show_photo_in_public_catalog)

        legacy_payload = {"phone": "08123456789", "bio": "Updated from an older app"}
        self.assertEqual(client.post(edit_url, legacy_payload, **headers).status_code, 302)
        updated = client.get(me_url).json()["profile"]
        self.assertEqual(updated["bio"], legacy_payload["bio"])
        self.assertIs(updated[field], True)

        response = client.post(edit_url, {**legacy_payload, field: "unexpected"}, **headers)
        self.assertIn(field, response.context["form"].errors)
        self.assertIs(client.get(me_url).json()["profile"][field], True)

        self.assertEqual(client.post(edit_url, {**legacy_payload, field: "false"}, **headers).status_code, 302)
        self.assertIs(client.get(me_url).json()["profile"][field], False)

    def test_creates_missing_profile(self):
        user = User.objects.create_user(username="tanpaprofil", password="x")
        self.client.force_login(user)
        resp = self.client.get(reverse("accounts:api_me"))
        self.assertEqual(resp.status_code, 200)
        self.assertTrue(Profile.objects.filter(user=user).exists())

    def test_deactivated_session_is_rejected(self):
        user, _ = make_user()
        self.client.force_login(user)
        user.is_active = False
        user.save()
        self.assertEqual(self.client.get(reverse("accounts:api_me")).status_code, 401)

    def test_reputation_is_empty_before_any_review(self):
        user, _ = make_user()
        self.client.force_login(user)
        profile = self.client.get(reverse("accounts:api_me")).json()["profile"]
        self.assertEqual(profile["reputation"], {"rating": None, "review_count": 0, "done_count": 0})

    def test_reputation_comes_from_the_shared_helper(self):
        user, _ = make_user()
        self.client.force_login(user)
        numbers = {"rating": 4.3, "review_count": 3, "done_count": 5}
        with mock.patch("accounts.serializers.get_reputation", return_value=numbers) as helper:
            profile = self.client.get(reverse("accounts:api_me")).json()["profile"]
        helper.assert_called_once_with(user)
        self.assertEqual(profile["reputation"], numbers)


class OnboardingApiTests(TestCase):
    def setUp(self):
        self.url = reverse("accounts:api_onboarding")
        self.user, self.profile = make_user(onboarded=False)
        self.client.force_login(self.user)

    def payload(self, **extra):
        data = {
            "phone": "0812-3456-7890",
            "location": "Kutek",
            "bio": "Suka naik gunung",
            "mode": "seller",
            "accept_privacy": "true",
        }
        data.update(extra)
        return data

    def assert_not_onboarded(self):
        self.profile.refresh_from_db()
        self.assertFalse(self.profile.is_onboarded)
        self.assertIsNone(self.profile.accepted_privacy_at)

    def test_anonymous_gets_401_json(self):
        self.client.logout()
        resp = self.client.post(self.url, self.payload())
        self.assertEqual(resp.status_code, 401)
        self.assertEqual(resp.json(), {"status": False, "message": SESSION_EXPIRED_MESSAGE})

    def test_get_not_allowed(self):
        self.assertEqual(self.client.get(self.url).status_code, 405)

    def test_completes_onboarding(self):
        resp = self.client.post(self.url, self.payload())
        self.assertEqual(resp.status_code, 200)
        data = resp.json()
        self.assertTrue(data["status"])
        self.assertTrue(data["profile"]["is_onboarded"])
        self.assertEqual(data["profile"]["phone"], "081234567890")
        self.assertTrue(data["profile"]["is_seller"])
        self.assertIsNone(data["profile"]["photo_url"])
        self.profile.refresh_from_db()
        self.assertTrue(self.profile.is_onboarded)
        self.assertIsNotNone(self.profile.accepted_privacy_at)
        self.assertEqual(self.profile.location, "Kutek")
        self.assertEqual(self.profile.bio, "Suka naik gunung")

    def test_saves_photo_when_sent(self):
        media = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, media, ignore_errors=True)
        with override_settings(MEDIA_ROOT=media):
            resp = self.client.post(self.url, self.payload(photo=image_upload()))
        self.assertEqual(resp.status_code, 200)
        self.assertTrue(resp.json()["profile"]["photo_url"].startswith("http://testserver/"))

    def test_privacy_consent_is_required(self):
        resp = self.client.post(self.url, self.payload(accept_privacy="false"))
        self.assertEqual(resp.status_code, 400)
        data = resp.json()
        self.assertFalse(data["status"])
        self.assertEqual(data["message"], "Kamu harus menyetujui Kebijakan Privasi & Ketentuan Pinjemin.")
        self.assertEqual(list(data["errors"]), ["accept_privacy"])
        self.assert_not_onboarded()

    def test_lists_every_field_error(self):
        resp = self.client.post(self.url, self.payload(phone="abc", mode="admin"))
        self.assertEqual(resp.status_code, 400)
        errors = resp.json()["errors"]
        self.assertEqual(errors["phone"], ["Nomor WhatsApp tidak valid. Contoh: 08123456789."])
        self.assertIn("mode", errors)
        self.assert_not_onboarded()

    def test_phone_is_required(self):
        resp = self.client.post(self.url, self.payload(phone=""))
        self.assertEqual(resp.json()["message"], "Nomor WhatsApp wajib diisi.")

    def test_rejects_photo_format_other_than_jpg_or_png(self):
        resp = self.client.post(self.url, self.payload(photo=image_upload("foto.gif", "GIF")))
        self.assertEqual(resp.status_code, 400)
        self.assertEqual(resp.json()["errors"]["photo"], ["Format foto harus JPG, JPEG, atau PNG."])
        self.assert_not_onboarded()

    def test_already_onboarded_returns_409_and_keeps_data(self):
        self.profile.is_onboarded = True
        self.profile.phone = "08111111111"
        self.profile.save()
        resp = self.client.post(self.url, self.payload())
        self.assertEqual(resp.status_code, 409)
        data = resp.json()
        self.assertFalse(data["status"])
        self.assertEqual(data["message"], ALREADY_ONBOARDED_MESSAGE)
        self.assertTrue(data["profile"]["is_onboarded"])
        self.profile.refresh_from_db()
        self.assertEqual(self.profile.phone, "08111111111")

    def test_csrf_is_enforced(self):
        client = Client(enforce_csrf_checks=True)
        client.force_login(self.user)
        no_token = client.post(self.url, self.payload())
        self.assertEqual(no_token.status_code, 403)
        self.assertEqual(no_token.json()["message"], CSRF_FAILED_MESSAGE)
        self.assert_not_onboarded()

        client.get(reverse("accounts:api_me"))
        token = client.cookies["csrftoken"].value
        with_token = client.post(self.url, self.payload(), HTTP_X_CSRFTOKEN=token)
        self.assertEqual(with_token.status_code, 200)

    def test_accepts_json_body(self):
        resp = self.client.post(self.url, self.payload(accept_privacy=True), content_type="application/json")
        self.assertEqual(resp.status_code, 200)
        self.assertTrue(resp.json()["profile"]["is_onboarded"])


class DeactivateApiTests(TestCase):
    def setUp(self):
        self.url = reverse("accounts:api_deactivate")
        self.user, self.profile = make_user()
        self.client.force_login(self.user)

    def assert_still_active(self):
        self.user.refresh_from_db()
        self.profile.refresh_from_db()
        self.assertTrue(self.user.is_active)
        self.assertIsNone(self.profile.deactivated_at)
        self.assertIn("_auth_user_id", self.client.session)

    def test_anonymous_gets_401_json(self):
        self.client.logout()
        for resp in (self.client.get(self.url), self.client.post(self.url, {"confirm": "yes"})):
            self.assertEqual(resp.status_code, 401)
            self.assertEqual(resp.json(), {"status": False, "message": SESSION_EXPIRED_MESSAGE})

    def test_nothing_blocks_a_fresh_account(self):
        resp = self.client.get(self.url)
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.json(), {"status": True, "blocking": []})
        self.assertIn("no-cache", resp["Cache-Control"])

    def test_lists_running_transactions(self):
        owner, _ = make_user(username="bagas", npm="2506600001")
        make_order(owner, self.user, status=Pesanan.Status.CONFIRMED)
        make_order(owner, self.user, status=Pesanan.Status.COMPLETED)

        blocking = self.client.get(self.url).json()["blocking"]

        self.assertEqual(len(blocking), 1)
        self.assertIn("Proyektor", blocking[0]["label"])
        self.assertEqual(blocking[0]["status"], Pesanan.Status.CONFIRMED.label)

    def test_confirmation_is_required(self):
        for data in ({}, {"confirm": "no"}):
            resp = self.client.post(self.url, data)
            self.assertEqual(resp.status_code, 400)
            self.assertEqual(resp.json(), {"status": False, "message": DEACTIVATE_CONFIRM_MESSAGE})
        self.assert_still_active()

    def test_running_transaction_blocks_with_409(self):
        blocking = [{"label": "Pesanan berjalan", "status": "Terkonfirmasi"}]
        with mock.patch("accounts.api_views.get_blocking_transactions", return_value=blocking):
            resp = self.client.post(self.url, {"confirm": "yes"})
        self.assertEqual(resp.status_code, 409)
        self.assertEqual(
            resp.json(), {"status": False, "message": DEACTIVATE_BLOCKED_MESSAGE, "blocking": blocking}
        )
        self.assert_still_active()

    def test_deactivates_and_ends_the_session(self):
        resp = self.client.post(self.url, {"confirm": "yes"})

        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.json(), {"status": True, "message": DEACTIVATED_MESSAGE})
        self.user.refresh_from_db()
        self.profile.refresh_from_db()
        self.assertFalse(self.user.is_active)
        self.assertIsNotNone(self.profile.deactivated_at)
        self.assertNotIn("_auth_user_id", self.client.session)
        self.assertEqual(self.client.get(reverse("accounts:api_me")).status_code, 401)

    def test_sso_login_reactivates_the_account(self):
        self.client.post(self.url, {"confirm": "yes"})
        with mock.patch("accounts.api_views.validate_ticket", return_value=SSO_RESULT):
            resp = self.client.post(reverse("accounts:api_sso_exchange"), {"ticket": "ST-1"})
        self.assertEqual(resp.status_code, 200)
        self.assertTrue(resp.json()["reactivated"])
        self.user.refresh_from_db()
        self.assertTrue(self.user.is_active)

    def test_accepts_json_body(self):
        resp = self.client.post(self.url, {"confirm": True}, content_type="application/json")
        self.assertEqual(resp.status_code, 200)

    def test_csrf_is_enforced(self):
        client = Client(enforce_csrf_checks=True)
        client.force_login(self.user)
        no_token = client.post(self.url, {"confirm": "yes"})
        self.assertEqual(no_token.status_code, 403)
        self.assertEqual(no_token.json()["message"], CSRF_FAILED_MESSAGE)
        self.assert_still_active()

        client.get(reverse("accounts:api_me"))
        token = client.cookies["csrftoken"].value
        with_token = client.post(self.url, {"confirm": "yes"}, HTTP_X_CSRFTOKEN=token)
        self.assertEqual(with_token.status_code, 200)
