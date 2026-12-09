from django.contrib import admin
from django.db import transaction

from transaksi.models import Pembayaran, Pesanan, Ulasan

from .models import Kategori, Lokasi, Barang


@admin.register(Kategori)
class KategoriAdmin(admin.ModelAdmin):
    list_display = ('nama', 'slug')
    prepopulated_fields = {'slug': ('nama',)}
    search_fields = ('nama', 'deskripsi')


@admin.register(Lokasi)
class LokasiAdmin(admin.ModelAdmin):
    list_display = ('nama_area', 'short_label', 'patokan', 'kode_pos')
    search_fields = ('nama_area', 'short_label', 'patokan')


def _force_delete_barang_queryset(queryset):
    """Hapus barang beserta relasi PROTECT (Pembayaran & Pesanan) khusus dari Django Admin."""
    barang_ids = list(queryset.values_list('pk', flat=True))
    if not barang_ids:
        return
    with transaction.atomic():
        Pembayaran.objects.filter(pesanan__barang_id__in=barang_ids).delete()
        Ulasan.objects.filter(barang_id__in=barang_ids).delete()
        Pesanan.objects.filter(barang_id__in=barang_ids).delete()
        Barang.objects.filter(pk__in=barang_ids).delete()


@admin.register(Barang)
class BarangAdmin(admin.ModelAdmin):
    list_display = (
        'nama_barang',
        'pemilik',
        'kategori',
        'jenis_penawaran',
        'tarif_per_hari',
        'lokasi',
        'status_penawaran',
        'dilihat_count',
        'created_at',
    )
    list_filter = ('jenis_penawaran', 'status_penawaran', 'kategori', 'lokasi')
    search_fields = ('nama_barang', 'deskripsi', 'pemilik__username')
    readonly_fields = ('dilihat_count', 'created_at', 'updated_at')

    def get_deleted_objects(self, objs, request):
        deleted_objects, model_count, perms_needed, protected = super().get_deleted_objects(
            objs, request
        )
        # Izinkan admin menghapus barang meski memiliki relasi PROTECT (Pesanan/Pembayaran),
        # sambil tetap mempertahankan proteksi on_delete=PROTECT untuk pengguna biasa.
        if self.has_delete_permission(request):
            perms_needed = set()
            protected = []
        return deleted_objects, model_count, perms_needed, protected

    def delete_model(self, request, obj):
        _force_delete_barang_queryset(Barang.objects.filter(pk=obj.pk))

    def delete_queryset(self, request, queryset):
        _force_delete_barang_queryset(queryset)
