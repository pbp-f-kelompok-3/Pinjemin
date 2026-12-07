"""DRF endpoint for the Pusat Bantuan screen in the Pinjemin Flutter app."""
from rest_framework.response import Response

from accounts.api_views import PinjeminAPIView

from .models import HelpCenterSetting


class ContactView(PinjeminAPIView):
    """
    GET: the Customer Care WhatsApp link set in Django admin.
    whatsapp_url is null when no number is set or the button is turned off, so the
    number itself never has to live in the app or in the repository.
    """

    def get(self, request):
        return Response({"status": True, "whatsapp_url": HelpCenterSetting.load().whatsapp_url or None})
