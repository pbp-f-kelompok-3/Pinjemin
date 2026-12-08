from django.conf import settings
from django.test import SimpleTestCase, TestCase
from rest_framework import exceptions
from rest_framework.test import APIRequestFactory

from pinjemin.api_exceptions import custom_exception_handler


class ApiDocsTests(SimpleTestCase):
    def test_openapi_schema_endpoint_returns_valid_spec(self):
        response = self.client.get("/api/schema/")
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(data["openapi"], "3.0.3")
        self.assertIn("/akun/api/me/", data["paths"])
        self.assertIn("/api/lokasi-penjemputan/", data["paths"])
        self.assertIn("/api/pesanan/", data["paths"])

    def test_swagger_and_redoc_pages_render(self):
        swagger = self.client.get("/api/docs/")
        self.assertEqual(swagger.status_code, 200)
        self.assertContains(swagger, "swagger-ui")
        self.assertContains(swagger, "/api/schema/")

        redoc = self.client.get("/api/redoc/")
        self.assertEqual(redoc.status_code, 200)
        self.assertContains(redoc, "redoc")
        self.assertContains(redoc, "/api/schema/")


class GlobalExceptionHandlerTests(TestCase):
    def setUp(self):
        self.factory = APIRequestFactory()

    def test_formats_authentication_and_throttle_errors(self):
        request = self.factory.get("/api/pesanan/")
        auth_resp = custom_exception_handler(
            exceptions.NotAuthenticated(), {"request": request}
        )
        self.assertIsNotNone(auth_resp)
        self.assertEqual(auth_resp.status_code, 401)
        self.assertFalse(auth_resp.data["status"])
        self.assertEqual(auth_resp.data["code"], 401)
        self.assertIn("message", auth_resp.data)

        throttle_resp = custom_exception_handler(
            exceptions.Throttled(wait=30), {"request": request}
        )
        self.assertIsNotNone(throttle_resp)
        self.assertEqual(throttle_resp.status_code, 429)
        self.assertFalse(throttle_resp.data["status"])
        self.assertIn("30 detik", throttle_resp.data["message"])

    def test_drf_throttling_and_exception_handler_configured(self):
        drf = settings.REST_FRAMEWORK
        self.assertIn("rest_framework.throttling.AnonRateThrottle", drf["DEFAULT_THROTTLE_CLASSES"])
        self.assertIn("rest_framework.throttling.UserRateThrottle", drf["DEFAULT_THROTTLE_CLASSES"])
        self.assertEqual(drf["DEFAULT_THROTTLE_RATES"]["anon"], "120/minute")
        self.assertEqual(drf["DEFAULT_THROTTLE_RATES"]["user"], "300/minute")
        self.assertEqual(
            drf["EXCEPTION_HANDLER"],
            "pinjemin.api_exceptions.custom_exception_handler",
        )
