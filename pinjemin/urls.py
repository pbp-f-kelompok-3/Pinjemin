"""
URL configuration for pinjemin project.

The `urlpatterns` list routes URLs to views. For more information please see:
    https://docs.djangoproject.com/en/5.2/topics/http/urls/
Examples:
Function views
    1. Add an import:  from my_app import views
    2. Add a URL to urlpatterns:  path('', views.home, name='home')
Class-based views
    1. Add an import:  from other_app.views import Home
    2. Add a URL to urlpatterns:  path('', Home.as_view(), name='home')
Including another URLconf
    1. Import the include() function: from django.urls import include, path
    2. Add a URL to urlpatterns:  path('blog/', include('blog.urls'))
"""
from django.contrib import admin
from django.urls import path, include
from django.conf import settings
from django.views.generic import TemplateView

from pinjemin import views

urlpatterns = [
    path('admin/', admin.site.urls),
    path('api/', include('locations.api_urls')),
    path("akun/", include("accounts.urls")),
    path('', views.home, name='home'),
    path("categories/", include("categories.urls")),
    path('lokasi/', include('locations.urls')),
    path('bantuan/', include('help_center.urls')),
    path('barang/', include('barang.urls')),
    path('api/', include('transaksi.api_urls')),
    path('transaksi/', include('transaksi.urls')),
    # PWS/Gunicorn does not serve MEDIA_ROOT automatically; unlike static assets,
    # uploaded product/profile photos are not part of WhiteNoise's collectstatic.
    path(f"{settings.MEDIA_URL.lstrip('/')}<path:path>", views.uploaded_media, name='uploaded_media'),
     # API endpoint
    path("api/v1/", include("categories.api_urls")),
    # Django REST Framework
    path("api-auth/", include("rest_framework.urls")),
]
