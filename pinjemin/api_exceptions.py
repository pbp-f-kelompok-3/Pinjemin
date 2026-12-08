from rest_framework import exceptions
from rest_framework.views import exception_handler


def custom_exception_handler(exc, context):
    """Standardize DRF error payloads across all mobile & web API endpoints."""
    response = exception_handler(exc, context)
    if response is None:
        return None

    if isinstance(exc, (exceptions.NotAuthenticated, exceptions.AuthenticationFailed)):
        message = "Sesi kamu berakhir atau belum masuk. Silakan login kembali."
    elif isinstance(exc, exceptions.Throttled):
        wait = int(exc.wait) if exc.wait else 60
        message = f"Terlalu banyak permintaan. Coba lagi dalam {wait} detik."
    elif isinstance(exc, exceptions.PermissionDenied):
        message = str(exc.detail)
    elif isinstance(response.data, dict) and "detail" in response.data:
        message = str(response.data["detail"])
    else:
        message = "Permintaan tidak dapat diproses. Periksa data yang dikirim."

    response.data = {
        "status": False,
        "code": response.status_code,
        "message": message,
        "errors": response.data,
    }
    return response
