from rest_framework import serializers

from .models import Pesanan


class JadwalSerializer(serializers.Serializer):
    mulai = serializers.DateTimeField()
    durasi = serializers.IntegerField(min_value=1, max_value=365)


class DraftSerializer(JadwalSerializer):
    barang_id = serializers.IntegerField(min_value=1)
    draft_id = serializers.UUIDField(required=False)


class PesananSerializer(serializers.ModelSerializer):
    item_name = serializers.CharField(source="nama_barang")
    partner_name = serializers.SerializerMethodField()
    role = serializers.SerializerMethodField()
    payment_status = serializers.SerializerMethodField()
    refund_status = serializers.SerializerMethodField()
    pickup_location = serializers.SerializerMethodField()
    actions = serializers.SerializerMethodField()
    stage = serializers.CharField(source="tahap_pesanan")

    class Meta:
        model = Pesanan
        fields = (
            "id", "item_name", "role", "partner_name", "status", "stage",
            "payment_status", "refund_status", "pickup_location", "actions",
            "mulai", "selesai", "durasi", "tarif_per_hari", "total", "created_at",
            "batas_bayar", "diterima_at", "alasan_pembatalan",
        )

    def get_role(self, order):
        return "borrower" if order.peminjam_id == self.context["user"].pk else "owner"

    def get_partner_name(self, order):
        partner = order.pemilik if self.get_role(order) == "borrower" else order.peminjam
        return partner.get_full_name() or partner.get_username()

    def get_payment_status(self, order):
        return order.active_payments[0].status_label if order.active_payments else None

    def get_refund_status(self, order):
        for payment in order.refund_payments:
            return payment.get_refund_status_display()
        return None

    def get_pickup_location(self, order):
        if order.status == Pesanan.Status.DRAFT or not isinstance(order.lokasi_snapshot, dict):
            return None
        location = order.lokasi_snapshot
        return " · ".join(filter(None, (location.get("label"), location.get("alamat"), location.get("patokan"))))

    def get_actions(self, order):
        status = Pesanan.Status
        if self.get_role(order) == "owner":
            return ["return"] if order.status == status.CONFIRMED and order.diterima_at else []
        if order.status == status.DRAFT:
            return ["edit", "delete", "submit"]
        actions = []
        if order.status == status.WAITING and order.bisa_diubah:
            actions += ["edit", "pay"]
        if order.active_payments and order.active_payments[0].gateway_started:
            actions.append("check-payment")
        if order.bisa_dibatalkan:
            actions.append("cancel")
        if order.status == status.CONFIRMED and not order.diterima_at:
            actions.append("receive")
        return actions
