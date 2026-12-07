from django.conf import settings
from django.shortcuts import render
from django.views.static import serve as serve_media_file

from barang.services import filter_public_catalog, parse_catalog_filters
from categories.models import Category


def uploaded_media(request, path):
    """Serve public uploads (barang/profile photos) from MEDIA_ROOT on PWS."""
    return serve_media_file(request, path, document_root=settings.MEDIA_ROOT)


def home(request):
    categories = Category.objects.all().order_by("name")

    filters, _ = parse_catalog_filters(request.GET)
    items = filter_public_catalog(**filters).select_related('pemilik', 'pemilik__profile')
    kategori_id = filters['kategori']
    selected_category = categories.filter(pk=kategori_id).first() if kategori_id is not None else None
    min_price_value = filters['min_price']
    max_price_value = filters['max_price']

    context = {
        "categories": categories,
        "barang_list": items,
        "current_q": filters['q'],
        "current_kategori": str(kategori_id) if kategori_id is not None else '',
        "selected_category": selected_category,
        "current_price_type": filters['price_type'],
        "current_min_price": min_price_value if min_price_value is not None else "",
        "current_max_price": max_price_value if max_price_value is not None else "",
        "min_price": min_price_value,
        "max_price": max_price_value,
        "current_sort": filters['sort'],
        "total_barang": items.count(),
        "nearby_tile_url": settings.OSM_TILE_URL,
    }

    return render(request, "home.html", context)
