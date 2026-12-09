"""
@module: pinjemin.barang.views
@author: Fauzan Taqiy Santosa (NPM: 2506607272)
@feature: Manajemen Barang (Dashboard Barang Saya, Tambah, Edit, Hapus, dan API JSON/XML)
@framework: Django 5.0+ MVT
"""

from django.shortcuts import render, redirect, get_object_or_404
from django.contrib.auth.decorators import login_required
from django.views.decorators.http import require_POST
from django.views.decorators.csrf import csrf_exempt
from django.contrib import messages
from django.core.paginator import Paginator
from django.core import serializers
from django.http import HttpResponse, JsonResponse, Http404
from django.urls import reverse
from django.views.decorators.http import require_GET
from django.views.decorators.cache import never_cache
from django.conf import settings
from django.db.models import Q, F, Exists, OuterRef
from django.db.models.deletion import ProtectedError
from django.db import transaction
from rest_framework import status
from rest_framework.authentication import SessionAuthentication
from rest_framework.decorators import api_view, authentication_classes, parser_classes, permission_classes
from rest_framework.exceptions import ValidationError as ApiValidationError
from rest_framework.generics import ListAPIView, RetrieveAPIView
from rest_framework.pagination import PageNumberPagination
from rest_framework.parsers import MultiPartParser
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
import urllib.parse
import math
from .serializers import (
    BarangSerializer, BarangWriteSerializer, CatalogCategorySerializer, CatalogDetailSerializer, CatalogListItemSerializer,
)
from .models import Barang, Kategori, Lokasi
from categories.models import Category
from transaksi.models import Pesanan
from .forms import BarangForm, BarangEditForm
from .services import (
    filter_public_catalog, parse_catalog_filters, public_catalog, save_item_with_pickup, visible_item_locations,
)
from locations.services import nearby_items, pickup_context


@never_cache
@require_GET
def barang_terdekat(request):
    """Return public item pins ordered by distance from the visitor's device."""
    try:
        latitude = float(request.GET.get('latitude', ''))
        longitude = float(request.GET.get('longitude', ''))
        radius_km = float(request.GET.get('radius', '1'))
        if not (math.isfinite(latitude) and math.isfinite(longitude)
                and -90 <= latitude <= 90 and -180 <= longitude <= 180
                and radius_km in (1, 2)):
            raise ValueError
    except (TypeError, ValueError, OverflowError):
        return JsonResponse({'error': 'Lokasi atau radius pencarian tidak valid.'}, status=400)

    items = nearby_items(latitude, longitude, radius_km)
    return JsonResponse({'items': items, 'radius_km': int(radius_km)})


@login_required
def dashboard_barang_saya(request):
    """
    DASHBOARD BARANG SAYA (Fauzan Taqiy Santosa)
    Menampilkan seluruh inventaris barang milik pengguna yang login:
    - Metrik: Total Barang, Barang Tersedia, Sedang Dipinjam, Tidak Aktif.
    - Filter tab status: Semua, Tersedia, Sedang Dipinjam, Tidak Aktif.
    - Pencarian teks & filter kategori.
    - Pengurutan (terbaru, nama, tarif, populer).
    - Paginasi daftar barang.
    """
    user = request.user
    queryset = Barang.objects.filter(pemilik=user).select_related('kategori', 'lokasi')

    # Metrik Ringkasan
    total_barang = queryset.count()
    barang_tersedia = sum(1 for b in queryset if b.status_penawaran == 'aktif' and not b.is_sedang_dipinjam)
    sedang_dipinjam = sum(1 for b in queryset if b.is_sedang_dipinjam)
    tidak_aktif = queryset.filter(status_penawaran='nonaktif').count()
    pesanan_masuk_count = Pesanan.objects.filter(pemilik=user).exclude(status=Pesanan.Status.DRAFT).count()

    # Filter Tab
    tab = request.GET.get('tab', 'semua')
    if tab == 'tersedia':
        queryset = [b for b in queryset if b.status_penawaran == 'aktif' and not b.is_sedang_dipinjam]
    elif tab == 'sedang_dipinjam':
        queryset = [b for b in queryset if b.is_sedang_dipinjam]
    elif tab == 'tidak_aktif':
        queryset = queryset.filter(status_penawaran='nonaktif')

    # Filter Kategori
    kategori_id = request.GET.get('kategori')
    if kategori_id and kategori_id != 'all':
        if isinstance(queryset, list):
            queryset = [b for b in queryset if str(b.kategori_id) == str(kategori_id)]
        else:
            queryset = queryset.filter(kategori_id=kategori_id)

    # Search query
    q = request.GET.get('q', '').strip()
    if q:
        if isinstance(queryset, list):
            queryset = [
                b for b in queryset
                if q.lower() in b.nama_barang.lower() or q.lower() in b.deskripsi.lower()
            ]
        else:
            queryset = queryset.filter(Q(nama_barang__icontains=q) | Q(deskripsi__icontains=q))

    # Sorting
    sort = request.GET.get('sort', 'terbaru')
    if isinstance(queryset, list):
        if sort == 'nama_asc':
            queryset.sort(key=lambda x: x.nama_barang.lower())
        elif sort == 'harga_asc':
            queryset.sort(key=lambda x: x.tarif_per_hari)
        elif sort == 'sering_dipinjam':
            queryset.sort(key=lambda x: x.dilihat_count, reverse=True)
        else:
            queryset.sort(key=lambda x: x.created_at, reverse=True)
    else:
        if sort == 'nama_asc':
            queryset = queryset.order_by('nama_barang')
        elif sort == 'harga_asc':
            queryset = queryset.order_by('tarif_per_hari')
        elif sort == 'sering_dipinjam':
            queryset = queryset.order_by('-dilihat_count')
        else:
            queryset = queryset.order_by('-created_at')

    # Paginasi (6 item per halaman)
    paginator = Paginator(queryset, 6)
    page_number = request.GET.get('page', 1)
    page_obj = paginator.get_page(page_number)

    kategori_list = Category.objects.all()
    lokasi_list = visible_item_locations(request.user)

    context = {
        'page_obj': page_obj,
        'total_barang': total_barang,
        'barang_tersedia': barang_tersedia,
        'sedang_dipinjam': sedang_dipinjam,
        'tidak_aktif': tidak_aktif,
        'pesanan_masuk_count': pesanan_masuk_count,
        'kategori_list': kategori_list,
        'lokasi_list': lokasi_list,
        'active_tab': tab,
        'current_kategori': kategori_id or 'all',
        'current_q': q,
        'current_sort': sort,
    }
    return render(request, 'barang/dashboard.html', context)


@login_required
def tambah_barang(request):
    """
    FORM TAMBAH BARANG (Fauzan Taqiy Santosa)
    Daftarkan barang baru dengan foto produk asli, kategori, jenis penawaran, tarif, dan lokasi.
    Pemilik otomatis terisi dari request.user.
    """
    if request.method == 'POST':
        form = BarangForm(request.POST, request.FILES, user=request.user)
        if form.is_valid():
            barang = save_item_with_pickup(form, request.user)
            messages.success(
                request,
                f"Barang '{barang.nama_barang}' berhasil didaftarkan ke inventaris Barang Saya."
            )
            return redirect('barang:dashboard')
        else:
            messages.error(request, "Gagal mendaftarkan barang. Silakan periksa kesalahan berikut:")
            for field, errors in form.errors.items():
                field_label = form.fields[field].label if field in form.fields and form.fields[field].label else field
                unique_errs = list(dict.fromkeys(errors))
                for err in unique_errs:
                    messages.error(request, f"• {field_label}: {err}" if field != '__all__' else f"• {err}")
    else:
        form = BarangForm(user=request.user)

    kategori_list = Category.objects.all()
    lokasi_list = visible_item_locations(request.user)

    context = {
        'form': form,
        'kategori_list': kategori_list,
        'lokasi_list': lokasi_list,
        **pickup_context(request.user),
    }
    return render(request, 'barang/tambah.html', context)


@login_required
@transaction.atomic
def edit_barang(request, pk):
    """
    FORM EDIT BARANG (Fauzan Taqiy Santosa)
    Edit barang yang sudah ada. Hanya pemilik sah yang dapat mengakses.
    Menyediakan pengaturan Status Penawaran (Aktif vs Nonaktifkan Sementara).
    """
    barang = get_object_or_404(Barang.objects.select_for_update(), pk=pk, pemilik=request.user)

    if barang.transaksi_terkunci:
        messages.error(request, "Barang terkunci karena memiliki pesanan yang sudah dikonfirmasi.")
        return redirect('barang:dashboard')

    if request.method == 'POST':
        form = BarangEditForm(request.POST, request.FILES, instance=barang, user=request.user)
        if form.is_valid():
            save_item_with_pickup(form, request.user)
            messages.success(
                request,
                f"Perubahan informasi barang '{barang.nama_barang}' berhasil disimpan."
            )
            return redirect('barang:dashboard')
        else:
            messages.error(request, "Gagal menyimpan perubahan barang. Silakan periksa kesalahan berikut:")
            for field, errors in form.errors.items():
                field_label = form.fields[field].label if field in form.fields and form.fields[field].label else field
                unique_errs = list(dict.fromkeys(errors))
                for err in unique_errs:
                    messages.error(request, f"• {field_label}: {err}" if field != '__all__' else f"• {err}")
    else:
        form = BarangEditForm(instance=barang, user=request.user)

    kategori_list = Category.objects.all()
    lokasi_list = visible_item_locations(request.user)

    context = {
        'form': form,
        'barang': barang,
        'kategori_list': kategori_list,
        'lokasi_list': lokasi_list,
        **pickup_context(request.user),
        'pickup_current_data': {
            'id': 'current',
            'label': form.current_pickup.nama_area,
            'address': form.current_pickup.full_address or form.current_pickup.patokan,
            'latitude': float(form.current_pickup.latitude) if form.current_pickup.latitude is not None else None,
            'longitude': float(form.current_pickup.longitude) if form.current_pickup.longitude is not None else None,
        },
    }
    return render(request, 'barang/edit.html', context)


@login_required
@require_POST
@transaction.atomic
def hapus_barang(request, pk):
    """
    PEMROSESAN HAPUS BARANG (Fauzan Taqiy Santosa)
    Backend view pemrosesan POST penghapusan barang:
    - Wajib POST dengan CSRF protection
    - Hanya pemilik sah
    - Memvalidasi Aturan Bisnis Rule #6: Barang yang sedang dipinjam TIDAK DAPAT dihapus.
    """
    barang = get_object_or_404(Barang.objects.select_for_update(), pk=pk, pemilik=request.user)

    if not barang.can_be_deleted():
        messages.error(
            request,
            f"Barang '{barang.nama_barang}' tidak dapat dihapus karena sudah memiliki draft atau riwayat pesanan."
        )
        return redirect('barang:dashboard')

    nama = barang.nama_barang
    barang.delete()
    messages.success(
        request,
        f"Barang '{nama}' telah berhasil dihapus dari inventaris Barang Saya."
    )
    return redirect('barang:dashboard')


@login_required
@require_POST
def hapus_barang_ajax(request, pk):
    """
    PEMROSESAN HAPUS BARANG VIA AJAX (Standar Tutorial 06 PBP - Fauzan Taqiy Santosa)
    Menghapus barang secara asinkronus tanpa me-refresh halaman:
    - Wajib login (@login_required) & hanya pemilik sah
    - Memvalidasi aturan bisnis: Barang yang sedang dipinjam aktif TIDAK DAPAT dihapus
    - Mengembalikan JsonResponse untuk manipulasi DOM sisi klien secara realtime
    """
    try:
        barang = Barang.objects.get(pk=pk, pemilik=request.user)
    except Barang.DoesNotExist:
        return JsonResponse({
            'status': 'error',
            'message': 'Barang tidak ditemukan atau Anda tidak memiliki hak akses.'
        }, status=404)

    if not barang.can_be_deleted():
        return JsonResponse({
            'status': 'error',
            'message': f"Barang '{barang.nama_barang}' tidak dapat dihapus karena saat ini sedang dalam masa peminjaman aktif!"
        }, status=400)

    nama = barang.nama_barang
    barang.delete()

    total_barang = Barang.objects.filter(pemilik=request.user).count()
    barang_tersedia = Barang.objects.filter(pemilik=request.user, status_penawaran='aktif').count()

    return JsonResponse({
        'status': 'success',
        'message': f"Barang '{nama}' telah berhasil dihapus.",
        'deleted_id': pk,
        'total_barang': total_barang,
        'barang_tersedia': barang_tersedia,
    }, status=200)


# ==============================================================================
# SERIALISASI DATA: JSON & XML (STANDAR PROYEK PBP FASILKOM UI & INTEGRASI FLUTTER)
# ==============================================================================

def show_json(request):
    """Mengembalikan seluruh barang aktif dalam format JSON untuk integrasi API / Flutter."""
    data = Barang.objects.filter(status_penawaran='aktif', pemilik__is_active=True).select_related('kategori', 'lokasi', 'pemilik')
    return HttpResponse(serializers.serialize("json", data), content_type="application/json")


def show_json_by_id(request, pk):
    """Mengembalikan data 1 barang spesifik berdasarkan ID dalam format JSON."""
    data = Barang.objects.filter(pk=pk, pemilik__is_active=True)
    return HttpResponse(serializers.serialize("json", data), content_type="application/json")


@login_required
def show_json_barang_saya(request):
    """Mengembalikan daftar barang milik pengguna yang sedang login dalam format JSON."""
    data = Barang.objects.filter(pemilik=request.user)
    return HttpResponse(serializers.serialize("json", data), content_type="application/json")


def show_xml(request):
    """Mengembalikan seluruh barang aktif dalam format XML (Standar PBP Fasilkom UI)."""
    data = Barang.objects.filter(status_penawaran='aktif', pemilik__is_active=True)
    return HttpResponse(serializers.serialize("xml", data), content_type="application/xml")


def show_xml_by_id(request, pk):
    """Mengembalikan data 1 barang spesifik berdasarkan ID dalam format XML."""
    data = Barang.objects.filter(pk=pk, pemilik__is_active=True)
    return HttpResponse(serializers.serialize("xml", data), content_type="application/xml")


@csrf_exempt
@login_required
@require_POST
def tambah_barang_ajax(request):
    """
    Endpoint AJAX POST untuk penambahan barang asinkronus atau integrasi Flutter.
    """
    form = BarangForm(request.POST, request.FILES, user=request.user)
    if form.is_valid():
        barang = save_item_with_pickup(form, request.user)

        return JsonResponse({
            'status': 'success',
            'message': f"Barang '{barang.nama_barang}' berhasil didaftarkan.",
            'barang_id': barang.pk,
            'nama_barang': barang.nama_barang,
            'tarif_per_hari': barang.tarif_per_hari,
            'jenis_penawaran': barang.jenis_penawaran,
        }, status=201)
    else:
        return JsonResponse({
            'status': 'error',
            'errors': form.errors,
        }, status=400)


def detail_barang(request, pk):
    """
    HALAMAN RINCIAN / DETAIL BARANG (Publik & Calon Peminjam)
    Menampilkan detail lengkap barang:
    - Foto produk asli ukuran penuh
    - Nama barang, kategori, jenis penawaran (sewa/gratis), tarif
    - Status ketersediaan (Tersedia / Sedang Dipinjam)
    - Deskripsi lengkap kondisi & aturan barang
    - Profil nama asli pemilik (nama lengkap dari Profile SSO UI)
    - Titik lokasi penjemputan interaktif pada peta Leaflet
    - Tombol aksi Pinjam Barang / Hubungi Pemilik via WhatsApp
    """
    barang = get_object_or_404(
        Barang.objects.select_related('kategori', 'lokasi', 'pemilik', 'pemilik__profile'),
        pk=pk
    )

    # Barang milik akun yang sudah dinonaktifkan tidak boleh dilihat siapa pun
    if not barang.pemilik.is_active:
        raise Http404("Barang tidak tersedia.")
    
    # Tambah counter dilihat jika bukan pemilik sendiri yang membuka halaman
    if not request.user.is_authenticated or request.user != barang.pemilik:
        Barang.objects.filter(pk=pk).update(dilihat_count=F('dilihat_count') + 1)
        barang.dilihat_count += 1

    is_owner = request.user.is_authenticated and request.user == barang.pemilik

    # Aturan Privasi & Keamanan:
    # Nomor WhatsApp pemilik HANYA boleh terbuka setelah peminjam membayar / pesanan terkonfirmasi.
    has_paid = False
    if request.user.is_authenticated and not is_owner:
        for rel_name in ['daftar_pesanan', 'pesanan_set', 'transaksi_set', 'transaksi']:
            manager = getattr(barang, rel_name, None)
            if manager is not None and hasattr(manager, 'filter'):
                if manager.filter(
                    peminjam=request.user,
                    status__in=['dikonfirmasi', 'selesai', 'dipinjam', 'aktif']
                ).exists():
                    has_paid = True
                    break

    # Format kontak WhatsApp pemilik jika berhak melihat (sudah membayar atau pemilik sendiri)
    profile = getattr(barang.pemilik, 'profile', None)
    phone = ''
    wa_link = ''
    if (has_paid or is_owner) and profile and profile.phone:
        raw_digits = ''.join(c for c in profile.phone if c.isdigit())
        if raw_digits.startswith('0'):
            phone = '62' + raw_digits[1:]
        elif raw_digits.startswith('62'):
            phone = raw_digits
        elif raw_digits:
            phone = '62' + raw_digits

        if phone:
            loc_label = barang.lokasi.short_label or barang.lokasi.nama_area
            wa_message = (
                f"Halo {barang.nama_pemilik_lengkap}, saya peminjam '{barang.nama_barang}' di Pinjemin UI. "
                f"Pembayaran peminjaman saya telah terkonfirmasi. Mari atur waktu dan penyerahan barang di {loc_label}."
            )
            wa_link = f"https://wa.me/{phone}?text={urllib.parse.quote(wa_message)}"

    can_view_pickup = is_owner or has_paid
    location = barang.lokasi
    pickup_detail_data = None
    # A public visitor may see the pickup *area* to compare nearby items, but
    # never the exact meeting point.  The owner and a borrower with a confirmed
    # order receive the precise point and the navigation link below.
    if location.latitude is not None and location.longitude is not None:
        latitude = float(location.latitude)
        longitude = float(location.longitude)
        pickup_detail_data = {
            'label': location.short_label or location.nama_area,
            'latitude': latitude if can_view_pickup else round(latitude, 3),
            'longitude': longitude if can_view_pickup else round(longitude, 3),
            'isApproximate': not can_view_pickup,
            'tileUrl': settings.OSM_TILE_URL,
        }

    context = {
        'barang': barang,
        'profile': profile,
        'can_view_pickup': can_view_pickup,
        'pickup_detail_data': pickup_detail_data,
        'phone': phone,
        'wa_link': wa_link,
        'is_owner': is_owner,
        'has_paid': has_paid,
    }
    return render(request, 'barang/detail.html', context)


class CatalogPagination(PageNumberPagination):
    page_size = 20


class PublicCatalogList(ListAPIView):
    authentication_classes = []
    permission_classes = [AllowAny]
    serializer_class = CatalogListItemSerializer
    pagination_class = CatalogPagination

    def get_queryset(self):
        filters, errors = parse_catalog_filters(self.request.query_params)
        if errors:
            raise ApiValidationError({key: [message] for key, message in errors.items()})
        return filter_public_catalog(**filters).select_related('pemilik__profile')

    def list(self, request, *args, **kwargs):
        response = super().list(request, *args, **kwargs)
        response['X-Catalog-Filters'] = '1'
        return response


class PublicCatalogCategories(ListAPIView):
    authentication_classes = []
    permission_classes = [AllowAny]
    queryset = Category.objects.order_by('name', 'pk')
    serializer_class = CatalogCategorySerializer
    pagination_class = None


class PublicCatalogDetail(RetrieveAPIView):
    authentication_classes = []
    permission_classes = [AllowAny]
    queryset = public_catalog().select_related('pemilik__profile')
    serializer_class = CatalogDetailSerializer


@never_cache
@api_view(['GET'])
@authentication_classes([SessionAuthentication])
@permission_classes([IsAuthenticated])
def catalog_action_context(request, pk):
    item = get_object_or_404(public_catalog().select_related('pemilik__profile'), pk=pk)
    is_owner = item.pemilik_id == request.user.pk
    profile = getattr(item.pemilik, 'profile', None)
    profile_path = None
    if profile and profile.is_onboarded and not profile.is_deactivated:
        profile_path = reverse('accounts:profile_public', kwargs={'pk': profile.pk})
    return Response({
        'is_owner': is_owner,
        'can_open_schedule_preview': not is_owner and not item.is_sedang_dipinjam,
        'profile_path': profile_path,
    })


def _barang_api_queryset(owner):
    orders = Pesanan.objects.filter(barang_id=OuterRef('pk'))
    return Barang.objects.filter(pemilik=owner).select_related('kategori', 'lokasi').annotate(
        bisa_edit=~Exists(orders.filter(status=Pesanan.Status.CONFIRMED)),
        bisa_hapus=~Exists(orders),
    ).order_by('-created_at', '-pk')


def _simpan_barang_api(request, barang=None):
    serializer = BarangWriteSerializer(barang, data=request.data, context={'owner': request.user})
    try:
        serializer.is_valid(raise_exception=True)
        saved = serializer.save()
    except ApiValidationError as exc:
        return Response(
            {'detail': 'Periksa kembali data barang.', 'errors': exc.detail},
            status=status.HTTP_400_BAD_REQUEST,
        )
    saved = _barang_api_queryset(request.user).get(pk=saved.pk)
    return Response(
        BarangSerializer(saved).data,
        status=status.HTTP_201_CREATED if barang is None else status.HTTP_200_OK,
    )


@api_view(['GET', 'POST'])
@authentication_classes([SessionAuthentication])
@permission_classes([IsAuthenticated])
@parser_classes([MultiPartParser])
def api_daftar_barang(request):
    if request.method == 'POST':
        return _simpan_barang_api(request)
    return Response(BarangSerializer(_barang_api_queryset(request.user), many=True).data)


@api_view(['GET', 'PATCH', 'DELETE'])
@authentication_classes([SessionAuthentication])
@permission_classes([IsAuthenticated])
@parser_classes([MultiPartParser])
def api_detail_barang(request, pk):
    if request.method == 'GET':
        barang = get_object_or_404(_barang_api_queryset(request.user), pk=pk)
        return Response(BarangSerializer(barang).data)

    with transaction.atomic():
        barang = get_object_or_404(Barang.objects.select_for_update(), pk=pk, pemilik=request.user)
        if request.method == 'PATCH':
            if barang.transaksi_terkunci:
                return Response(
                    {'code': 'barang_terkunci', 'detail': 'Barang memiliki pesanan yang sudah dikonfirmasi.'},
                    status=status.HTTP_409_CONFLICT,
                )
            return _simpan_barang_api(request, barang)

        try:
            if barang.can_be_deleted():
                barang.delete()
                return Response(status=status.HTTP_204_NO_CONTENT)
        except ProtectedError:
            pass
        return Response(
            {'code': 'ada_riwayat_pesanan', 'detail': 'Barang sudah memiliki draft atau riwayat pesanan.'},
            status=status.HTTP_409_CONFLICT,
        )


@api_view(['GET'])
@authentication_classes([SessionAuthentication])
@permission_classes([IsAuthenticated])
def api_pilihan_barang(request):
    categories = Category.objects.order_by('name').values('id', nama=F('name'))
    return Response(list(categories))
