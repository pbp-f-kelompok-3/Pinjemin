from django.core.exceptions import ValidationError
from django.db.models import Prefetch, Q
from django.shortcuts import get_object_or_404
from django.urls import reverse
from rest_framework.authentication import SessionAuthentication
from rest_framework.parsers import JSONParser
from rest_framework.permissions import IsAuthenticated
from rest_framework.renderers import JSONRenderer
from rest_framework.response import Response
from rest_framework.views import APIView

from barang.models import Barang

from . import gateway, services
from .api_serializers import DraftSerializer, JadwalSerializer, PesananSerializer
from .models import Pembayaran, Pesanan, Ulasan


class OrderSessionAuthentication(SessionAuthentication):
    def authenticate_header(self, request):
        return "Session"


class OrderAPI(APIView):
    authentication_classes = [OrderSessionAuthentication]
    permission_classes = [IsAuthenticated]
    parser_classes = [JSONParser]
    renderer_classes = [JSONRenderer]

    def handle_exception(self, exc):
        if isinstance(exc, ValidationError):
            return Response({"message": " ".join(exc.messages)}, status=400)
        if isinstance(exc, gateway.GatewayError):
            return Response({"message": str(exc)}, status=503)
        return super().handle_exception(exc)

    def orders(self, request):
        user = request.user
        return Pesanan.objects.filter(
            Q(peminjam=user) | Q(pemilik=user) & ~Q(status=Pesanan.Status.DRAFT)
        ).select_related("pemilik", "peminjam", "ulasan").prefetch_related(
            Prefetch("pembayaran", Pembayaran.objects.filter(aktif=True), to_attr="active_payments"),
            Prefetch("pembayaran", Pembayaran.objects.exclude(refund_status=Pembayaran.Refund.NONE),
                     to_attr="refund_payments"),
        )

    def data(self, request, orders, many=False):
        return PesananSerializer(orders, many=many, context={"user": request.user}).data

    def detail(self, request, pk):
        return get_object_or_404(self.orders(request), pk=pk)


class OrderCollection(OrderAPI):
    def get(self, request):
        services.maintain_orders()
        return Response({"results": self.data(request, self.orders(request), many=True)})

    def post(self, request):
        serializer = DraftSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            order = services.create_draft(request.user, serializer.validated_data["barang_id"],
                                          serializer.validated_data["mulai"], serializer.validated_data["durasi"],
                                          draft_id=serializer.validated_data.get("draft_id"))
        except Barang.DoesNotExist:
            return Response({"message": "Barang tidak ditemukan."}, status=404)
        return Response(self.data(request, self.detail(request, order.pk)), status=201)


class OrderDetail(OrderAPI):
    def get(self, request, pk):
        services.maintain_orders()
        return Response(self.data(request, self.detail(request, pk)))

    def patch(self, request, pk):
        order = self.detail(request, pk)
        serializer = JadwalSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        services.edit_schedule(pk, request.user, **serializer.validated_data)
        pending = reconcile_payments(order.pembayaran.filter(aktif=False, gateway_started=True))
        return self.updated(request, pk, pending)

    def delete(self, request, pk):
        self.detail(request, pk)
        services.delete_draft(pk, request.user)
        return Response(status=204)

    def updated(self, request, pk, warning=None):
        data = self.data(request, self.detail(request, pk))
        if warning:
            data["warning"] = warning
        return Response(data)


def reconcile_payments(payments):
    warning = None
    for payment in payments:
        try:
            services.reconcile(payment.pk)
        except (gateway.GatewayError, ValidationError):
            warning = "Status tagihan belum dapat diverifikasi. Periksa pembayaran kembali."
    return warning


class OrderAction(OrderDetail):
    action = None
    http_method_names = ["post", "options"]

    def post(self, request, pk):
        order = self.detail(request, pk)
        warning = None
        if self.action == "submit":
            services.maintain_orders()
            services.submit_order(pk, request.user)
        elif self.action == "cancel":
            services.cancel_order(pk, request.user)
            warning = reconcile_payments(order.pembayaran.all())
        elif self.action == "receive":
            services.receive_order(pk, request.user)
        elif self.action == "return":
            services.complete_order(pk, request.user)
        elif self.action == "pay":
            finish = request.build_absolute_uri(reverse("transaksi:detail", args=[pk]))
            return Response({"payment_url": services.payment_url(pk, request.user, finish)})
        elif self.action == "check-payment":
            warning = reconcile_payments(order.pembayaran.all())
            services.maintain_orders()
        elif self.action == "review":
            if order.peminjam_id != request.user.pk:
                raise ValidationError("Hanya peminjam yang dapat memberikan ulasan.")
            if order.status != Pesanan.Status.COMPLETED:
                raise ValidationError("Ulasan hanya dapat diberikan setelah transaksi selesai.")
            if hasattr(order, "ulasan"):
                raise ValidationError("Kamu sudah memberikan ulasan untuk pesanan ini.")
            raw_rating = request.data.get("rating")
            komentar = str(request.data.get("komentar", "")).strip()
            try:
                rating = int(raw_rating)
            except (TypeError, ValueError):
                raise ValidationError("Rating harus berupa angka 1 sampai 5.")
            if rating < 1 or rating > 5:
                raise ValidationError("Rating harus antara 1 sampai 5 bintang.")
            if not komentar:
                raise ValidationError("Tuliskan komentar ulasan terlebih dahulu.")
            if len(komentar) > 1000:
                raise ValidationError("Komentar maksimal 1000 karakter.")
            Ulasan.objects.create(
                pesanan=order,
                peminjam=request.user,
                pemilik=order.pemilik,
                barang=order.barang,
                rating=rating,
                komentar=komentar,
            )
        return self.updated(request, pk, warning)
