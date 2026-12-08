from django.urls import path

from .api_views import ContactView
from .views import HelpCenterView

app_name = "help_center"

urlpatterns = [
    path("", HelpCenterView.as_view(), name="help"),
    path("api/kontak/", ContactView.as_view(), name="api_contact"),
]