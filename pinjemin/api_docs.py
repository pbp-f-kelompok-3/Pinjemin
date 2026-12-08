from django.http import HttpResponse, JsonResponse
from django.views.decorators.http import require_GET


OPENAPI_SPEC = {
    "openapi": "3.0.3",
    "info": {
        "title": "Pinjemin REST API",
        "version": "1.0.0",
        "description": (
            "Dokumentasi REST API untuk aplikasi mobile & web Pinjemin "
            "(Autentikasi SSO UI, Katalog, Barang, Lokasi Penjemputan, dan Transaksi)."
        ),
    },
    "servers": [
        {"url": "https://roisul-umam-pinjemin.pws.cs.ui.ac.id", "description": "Production (PWS)"},
        {"url": "http://127.0.0.1:8000", "description": "Local Development"},
    ],
    "paths": {
        "/akun/api/sso/start/": {"get": {"tags": ["Auth & Profil"], "summary": "Ambil URL login SSO UI & CSRF token", "responses": {"200": {"description": "OK"}}}},
        "/akun/api/sso/exchange/": {"post": {"tags": ["Auth & Profil"], "summary": "Tukar tiket SSO dengan sesi Django", "responses": {"200": {"description": "OK"}}}},
        "/akun/api/me/": {"get": {"tags": ["Auth & Profil"], "summary": "Ambil profil pengguna aktif", "responses": {"200": {"description": "OK"}, "401": {"description": "Unauthorized"}}}},
        "/akun/profil/edit/": {"post": {"tags": ["Auth & Profil"], "summary": "Perbarui foto profil, WhatsApp, titik temu favorit, dan bio", "responses": {"302": {"description": "Updated"}}}},
        "/akun/mode/toggle/": {"post": {"tags": ["Auth & Profil"], "summary": "Ganti mode akun (renter / seller)", "responses": {"200": {"description": "OK"}}}},
        "/barang/api/katalog/": {"get": {"tags": ["Katalog & Barang"], "summary": "Daftar barang publik dengan pencarian, filter, dan paginasi", "responses": {"200": {"description": "OK"}}}},
        "/barang/api/": {"get": {"tags": ["Katalog & Barang"], "summary": "Daftar barang milik pengguna"}, "post": {"tags": ["Katalog & Barang"], "summary": "Tambah barang baru (multipart)"}},
        "/barang/api/{id}/": {"get": {"tags": ["Katalog & Barang"], "summary": "Detail barang"}, "patch": {"tags": ["Katalog & Barang"], "summary": "Edit barang"}, "delete": {"tags": ["Katalog & Barang"], "summary": "Hapus barang"}},
        "/api/lokasi-penjemputan/": {"get": {"tags": ["Lokasi"], "summary": "Daftar lokasi penjemputan tersimpan"}, "post": {"tags": ["Lokasi"], "summary": "Tambah lokasi penjemputan baru"}},
        "/api/lokasi-penjemputan/{id}/": {"patch": {"tags": ["Lokasi"], "summary": "Edit lokasi penjemputan"}, "delete": {"tags": ["Lokasi"], "summary": "Nonaktifkan lokasi penjemputan"}},
        "/api/barang-terdekat/": {"get": {"tags": ["Lokasi"], "summary": "Cari barang terdekat berdasarkan koordinat dan radius (1-2 km)", "responses": {"200": {"description": "OK"}}}},
        "/api/pesanan/": {"get": {"tags": ["Transaksi"], "summary": "Riwayat pesanan (Pesanan Saya / Pesanan Masuk)"}, "post": {"tags": ["Transaksi"], "summary": "Buat draft pesanan baru"}},
        "/api/pesanan/{uuid}/": {"get": {"tags": ["Transaksi"], "summary": "Detail pesanan"}, "patch": {"tags": ["Transaksi"], "summary": "Ubah jadwal pesanan"}, "delete": {"tags": ["Transaksi"], "summary": "Hapus draft pesanan"}},
        "/api/pesanan/{uuid}/{aksi}/": {"post": {"tags": ["Transaksi"], "summary": "Jalankan aksi pesanan (submit, pay, check-payment, receive, return, cancel)", "responses": {"200": {"description": "OK"}}}},
    },
}


@require_GET
def openapi_schema_view(request):
    return JsonResponse(OPENAPI_SPEC)


@require_GET
def swagger_ui_view(request):
    html = """<!doctype html>
<html lang="id">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>Pinjemin API — Swagger UI</title>
  <link rel="stylesheet" href="https://unpkg.com/swagger-ui-dist@5/swagger-ui.css" />
</head>
<body>
  <div id="swagger-ui"></div>
  <script src="https://unpkg.com/swagger-ui-dist@5/swagger-ui-bundle.js"></script>
  <script>
    SwaggerUIBundle({ url: '/api/schema/', dom_id: '#swagger-ui' });
  </script>
</body>
</html>"""
    return HttpResponse(html)


@require_GET
def redoc_ui_view(request):
    html = """<!doctype html>
<html lang="id">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>Pinjemin API — ReDoc</title>
</head>
<body>
  <redoc spec-url="/api/schema/"></redoc>
  <script src="https://cdn.redoc.ly/redoc/latest/bundles/redoc.standalone.js"></script>
</body>
</html>"""
    return HttpResponse(html)
