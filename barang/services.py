import re

from django.db import transaction
from django.db.models import Exists, OuterRef, Q

from transaksi.models import Pesanan
from .models import Barang, Lokasi


_PUBLIC_PICKUP_AREAS = {
    ('Area Kutek UI (Kukusan Teknik)', 'Kutek UI'): 'Kutek UI',
    ('Area Kukusan III (Kukusan, Beji)', 'Kukel'): 'Kukusan',
    ('Area Barel UI (Bawah Rel Pocin)', 'Barel UI'): 'Pondok Cina',
    ('Area Pocin (Pondok Cina)', 'Pocin'): 'Pondok Cina',
    ('Area Lingkungan Kampus UI Depok', 'Depok'): 'Kampus UI',
}


def public_pickup_area(location):
    if location.owner_id is not None or location.is_pickup_snapshot:
        return None
    return _PUBLIC_PICKUP_AREAS.get((location.nama_area, location.short_label))


def public_catalog():
    borrowed = Pesanan.objects.filter(
        barang_id=OuterRef('pk'), status=Pesanan.Status.CONFIRMED, diterima_at__isnull=False,
    )
    return (Barang.objects.filter(status_penawaran='aktif', pemilik__is_active=True)
            .select_related('kategori', 'lokasi')
            .annotate(catalog_borrowed=Exists(borrowed))
            .order_by('-created_at', '-pk'))


_CATALOG_ORDERS = {
    'terbaru': ('-created_at', '-pk'),
    'nama_asc': ('nama_barang', '-pk'),
    'nama_desc': ('-nama_barang', '-pk'),
    'harga_asc': ('tarif_per_hari', '-created_at', '-pk'),
    'harga_desc': ('-tarif_per_hari', '-created_at', '-pk'),
    'sering_dipinjam': ('-dilihat_count', '-created_at', '-pk'),
}


def _catalog_integer(value, minimum, maximum):
    if len(value) <= len(str(maximum)) and re.fullmatch(r'[0-9]+', value):
        number = int(value)
        if minimum <= number <= maximum:
            return number
    return None


def parse_catalog_filters(params):
    errors = {}
    q = params.get('q', '').strip()
    if len(q) > 200 or '\x00' in q:
        errors['q'] = 'Pencarian harus berupa teks yang valid, maksimal 200 karakter.'
        q = ''

    category = params.get('kategori', '').strip()
    category_id = None
    if category and category != 'all':
        category_id = _catalog_integer(category, 1, 2**63 - 1)
        if category_id is None:
            errors['kategori'] = 'Kategori harus berupa ID positif atau all.'

    price_type = params.get('price_type', '').strip()
    if price_type not in ('', 'gratis', 'sewa'):
        errors['price_type'] = 'Jenis harga harus gratis atau sewa.'
        price_type = ''

    prices = {}
    for key in ('min_price', 'max_price'):
        value = params.get(key, '').strip()
        prices[key] = _catalog_integer(value, 0, 2**31 - 1) if value else None
        if value and prices[key] is None:
            errors[key] = 'Harga harus berupa bilangan bulat dari 0 hingga 2147483647.'
    if (prices['min_price'] is not None and prices['max_price'] is not None
            and prices['min_price'] > prices['max_price']):
        errors['max_price'] = 'Harga maksimum tidak boleh kurang dari harga minimum.'

    sort = params.get('sort', '').strip() or 'terbaru'
    if sort not in _CATALOG_ORDERS:
        errors['sort'] = 'Pilihan urutan tidak dikenal.'
        sort = 'terbaru'

    return {'q': q, 'kategori': category_id, 'price_type': price_type, 'sort': sort, **prices}, errors


def filter_public_catalog(*, q, kategori, price_type, min_price, max_price, sort):
    items = public_catalog()
    if q:
        items = items.filter(Q(nama_barang__icontains=q) | Q(deskripsi__icontains=q)
                             | Q(kategori__name__icontains=q))
    if kategori is not None:
        items = items.filter(kategori_id=kategori)
    if price_type:
        items = items.filter(jenis_penawaran=price_type)
    if min_price is not None:
        items = items.filter(tarif_per_hari__gte=min_price)
    if max_price is not None:
        items = items.filter(tarif_per_hari__lte=max_price)
    return items.order_by(*_CATALOG_ORDERS[sort])


def visible_item_locations(user=None):
    legacy = Q(owner__isnull=True, is_pickup_snapshot=False)
    if user is not None and user.is_authenticated:
        return Lokasi.objects.filter(legacy | Q(owner=user))
    return Lokasi.objects.filter(legacy)


@transaction.atomic
def save_item_with_pickup(form, owner):
    item = form.save(commit=False)
    item.pemilik = owner
    source = form.cleaned_data.get('pickup_location')
    snapshot = None
    if source is not None:
        snapshot = (source.label, source.address)
    elif form.cleaned_data.get('pickup_mode') == 'current' and form.current_pickup is not None:
        current = form.current_pickup
        item.lokasi = current
        if (form.cleaned_data['pickup_latitude'], form.cleaned_data['pickup_longitude']) != (
                current.latitude, current.longitude):
            snapshot = (current.nama_area, current.full_address or current.patokan)
    if snapshot is not None:
        # Preserve old item locations and account history when the pickup point changes.
        label, address = snapshot
        item.lokasi = Lokasi.objects.create(
            owner=owner, nama_area=label, short_label=label[:50],
            patokan=address, full_address=address,
            kecamatan_kota='', kode_pos='',
            latitude=form.cleaned_data['pickup_latitude'],
            longitude=form.cleaned_data['pickup_longitude'], is_pickup_snapshot=True,
        )
    item.save()
    form.save_m2m()
    return item
