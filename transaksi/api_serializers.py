import urllib.parse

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
    whatsapp_url = serializers.SerializerMethodField()
    review = serializers.SerializerMethodField()
    actions = serializers.SerializerMethodField()
    stage = serializers.CharField(source="tahap_pesanan")

    class Meta:
        model = Pesanan
        fields = (
            "id", "item_name", "role", "partner_name", "status", "stage",
            "payment_status", "refund_status", "pickup_location", "whatsapp_url",
            "review", "actions", "mulai", "selesai", "durasi", "tarif_per_hari",
            "total", "created_at", "batas_bayar", "diterima_at", "alasan_pembatalan",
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

    def get_whatsapp_url(self, order):
        if order.status == Pesanan.Status.DRAFT:
            return None
        user = self.context["user"]
        is_borrower = order.peminjam_id == user.pk
        counterparty = order.pemilik if is_borrower else order.peminjam
        profile = getattr(counterparty, "profile", None)
        raw_digits = "".join(c for c in (profile.phone if profile else "") if c.isdigit())
        if raw_digits.startswith("0"):
            phone = "62" + raw_digits[1:]
        elif raw_digits.startswith("62"):
            phone = raw_digits
        elif raw_digits:
            phone = "62" + raw_digits
        else:
            return None
        snapshot = order.lokasi_snapshot if isinstance(order.lokasi_snapshot, dict) else {}
        loc_label = snapshot.get("label") or snapshot.get("alamat") or "titik temu kampus"
        counterparty_name = counterparty.get_full_name() or counterparty.get_username()
        sender_name = user.get_full_name() or user.get_username()
        wa_msg = (
            f"Halo {counterparty_name}, saya {sender_name} "
            f"({'peminjam' if is_borrower else 'pemilik'}) barang '{order.nama_barang}' di Pinjemin UI. "
            f"Mari koordinasikan serah terima barang di {loc_label}."
        )
        return f"https://wa.me/{phone}?text={urllib.parse.quote(wa_msg)}"

    def get_review(self, order):
        try:
            ulasan = order.ulasan
        except Exception:
            return None
        if ulasan is None:
            return None
        return {
            "rating": ulasan.rating,
            "komentar": ulasan.komentar,
            "created_at": ulasan.created_at.isoformat(),
        }

    def get_actions(self, order):
        status = Pesanan.Status
        if self.get_role(order) == "owner":
            return ["return"] if order.status == status.CONFIRMED and order.diterima_at else []
        if order.status == status.DRAFT:
            return ["edit", "delete", "submit"]
        actions = []
        if order.status == status.WAITING and order.bisa_diubah:
            actions += ["edit", "pay"]
        if (
            order.status != status.COMPLETED
            and order.active_payments
            and order.active_payments[0].gateway_started
        ):
            actions.append("check-payment")
        if order.bisa_dibatalkan:
            actions.append("cancel")
        if order.status == status.CONFIRMED and not order.diterima_at:
            actions.append("receive")
        if order.status == status.COMPLETED and self.get_review(order) is None:
            actions.append("review")
        return actions
