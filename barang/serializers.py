"""
@module: pinjemin.barang.serializers
@author: Fauzan Taqiy Santosa (NPM: 2506607272)
@feature: DRF Serializer untuk Integrasi Flutter/Mobile
@framework: Django REST Framework
"""

from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import UploadedFile
from django.utils.text import Truncator
from rest_framework import serializers

from .forms import BarangEditForm, BarangForm
from .models import Barang
from .services import public_pickup_area, save_item_with_pickup


class CatalogCategorySerializer(serializers.Serializer):
    id = serializers.IntegerField()
    nama = serializers.CharField(source='name')


class CatalogItemSerializer(serializers.Serializer):
    id = serializers.IntegerField()
    nama = serializers.CharField(source='nama_barang')
    deskripsi_ringkas = serializers.SerializerMethodField()
    kategori = CatalogCategorySerializer()
    jenis_penawaran = serializers.CharField()
    tarif_per_hari = serializers.IntegerField()
    foto_url = serializers.SerializerMethodField()
    ketersediaan = serializers.SerializerMethodField()
    area_penjemputan = serializers.SerializerMethodField()

    def get_deskripsi_ringkas(self, item):
        return Truncator(item.deskripsi).chars(140)

    def get_foto_url(self, item):
        if item.foto_utama:
            url = item.foto_utama.url
            if url.startswith('/') and not url.startswith('//') and '\\' not in url:
                return url
        return None

    def get_ketersediaan(self, item):
        return 'sedang_dipinjam' if item.is_sedang_dipinjam else 'tersedia'

    def get_area_penjemputan(self, item):
        return public_pickup_area(item.lokasi)


class CatalogDetailSerializer(CatalogItemSerializer):
    deskripsi = serializers.CharField()
    pemilik_nama = serializers.SerializerMethodField()

    def get_pemilik_nama(self, item):
        return None


class BarangSerializer(serializers.ModelSerializer):
    kategori_nama = serializers.CharField(source='kategori.name', read_only=True)
    lokasi_label = serializers.SerializerMethodField()
    bisa_edit = serializers.BooleanField(read_only=True)
    bisa_hapus = serializers.BooleanField(read_only=True)

    class Meta:
        model = Barang
        fields = [
            'id',
            'nama_barang',
            'deskripsi',
            'jenis_penawaran',
            'tarif_per_hari',
            'status_penawaran',
            'foto_utama',
            'kategori',
            'lokasi',
            'created_at',
            'kategori_nama',
            'lokasi_label',
            'bisa_edit',
            'bisa_hapus',
        ]
        read_only_fields = fields

    def get_lokasi_label(self, barang):
        return barang.lokasi.short_label or barang.lokasi.nama_area


class BarangWriteSerializer(serializers.BaseSerializer):
    fields_barang = ('nama_barang', 'deskripsi', 'kategori', 'jenis_penawaran', 'tarif_per_hari')
    fields_lokasi = ('pickup_location', 'pickup_latitude', 'pickup_longitude')

    def to_internal_value(self, data):
        item = self.instance
        fields = self.fields_barang + (('status_penawaran',) if item is not None else ())
        allowed = set(fields) | set(self.fields_lokasi) | {'foto_utama'}
        errors = {key: ['Field ini tidak dapat dikirim.'] for key in data if key not in allowed}
        if 'foto_utama' in data and not isinstance(data['foto_utama'], UploadedFile):
            errors['foto_utama'] = ['Unggah file foto yang valid.']
        if errors:
            raise serializers.ValidationError(errors)

        form_data = {field: data[field] for field in fields + self.fields_lokasi if field in data}
        files = {'foto_utama': data['foto_utama']} if 'foto_utama' in data else {}
        if item is not None:
            for field in fields:
                if field not in form_data:
                    form_data[field] = item.kategori_id if field == 'kategori' else getattr(item, field)
        form_data['pickup_mode'] = 'current' if item is not None and 'pickup_location' not in data else 'saved'
        form_class = BarangEditForm if item is not None else BarangForm
        form = form_class(form_data, files, instance=item, user=self.context['owner'])
        if not form.is_valid():
            raise serializers.ValidationError(dict(form.errors))
        return {'form': form}

    def create(self, validated_data):
        try:
            return save_item_with_pickup(validated_data['form'], self.context['owner'])
        except ValidationError as exc:
            errors = exc.message_dict if hasattr(exc, 'error_dict') else {'__all__': exc.messages}
            raise serializers.ValidationError(errors) from exc

    def update(self, instance, validated_data):
        return self.create(validated_data)
