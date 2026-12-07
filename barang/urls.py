"""
@module: pinjemin.barang.urls
@author: Fauzan Taqiy Santosa (NPM: 2506607272)
@feature: Manajemen Barang Routing
@framework: Django 5.0+ MVT
"""

from django.urls import path
from . import views

app_name = 'barang'

urlpatterns = [
    path('api/katalog/', views.PublicCatalogList.as_view(), name='api_katalog'),
    path('api/katalog/kategori/', views.PublicCatalogCategories.as_view(), name='api_katalog_kategori'),
    path('api/katalog/<int:pk>/', views.PublicCatalogDetail.as_view(), name='api_katalog_detail'),
    path('api/katalog/<int:pk>/aksi/', views.catalog_action_context, name='api_katalog_aksi'),
    path('api/terdekat/', views.barang_terdekat, name='nearby'),
    # Dashboard Inventaris Barang Saya (Fauzan Taqiy Santosa)
    path('saya/', views.dashboard_barang_saya, name='dashboard'),

    # Formulir Pengelolaan Barang
    path('tambah/', views.tambah_barang, name='tambah'),
    path('tambah-ajax/', views.tambah_barang_ajax, name='tambah_ajax'),
    path('<int:pk>/', views.detail_barang, name='detail'),
    path('<int:pk>/edit/', views.edit_barang, name='edit'),
    path('<int:pk>/hapus/', views.hapus_barang, name='hapus'),
    path('<int:pk>/hapus-ajax/', views.hapus_barang_ajax, name='hapus_ajax'),

    # Endpoint Serialisasi Data (Standar PBP Fasilkom UI & Integrasi Mobile/Flutter)
    path('json/', views.show_json, name='show_json'),
    path('json/saya/', views.show_json_barang_saya, name='show_json_barang_saya'),
    path('json/<int:pk>/', views.show_json_by_id, name='show_json_by_id'),
    path('xml/', views.show_xml, name='show_xml'),
    path('xml/<int:pk>/', views.show_xml_by_id, name='show_xml_by_id'),

    # DRF API Endpoint – Flutter/Mobile Integration (Fauzan Taqiy Santosa)
    path('api/', views.api_daftar_barang, name='api_barang'),
    path('api/pilihan/', views.api_pilihan_barang, name='api_pilihan_barang'),
    path('api/<int:pk>/', views.api_detail_barang, name='api_detail_barang'),
]
