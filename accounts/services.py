from decimal import ROUND_HALF_UP, Decimal

from django.db.models import Avg, Count, Q
from django.utils import timezone


def get_reputation(user):
    """
    Owner reputation shown on the web profile pages and in the app.

    rating: average of the reviews this user received as an owner, rounded half up
    to one decimal (4.25 -> 4.3), or None when there is no review yet.
    """
    from transaksi.models import Pesanan, Ulasan

    summary = Ulasan.objects.filter(pemilik=user).aggregate(average=Avg("rating"), total=Count("pk"))
    average = summary["average"]
    rating = None
    if average is not None:
        rating = float(Decimal(str(average)).quantize(Decimal("0.1"), rounding=ROUND_HALF_UP))
    return {
        "rating": rating,
        "review_count": summary["total"],
        "done_count": Pesanan.objects.filter(pemilik=user, status=Pesanan.Status.COMPLETED).count(),
    }


DEACTIVATE_BLOCKED_MESSAGE = "Akun belum bisa dinonaktifkan karena masih ada transaksi berjalan."
DEACTIVATE_CONFIRM_MESSAGE = "Centang konfirmasi dulu untuk melanjutkan."
DEACTIVATED_MESSAGE = (
    "Akunmu sudah dinonaktifkan. Login lagi dengan SSO UI kapan saja untuk mengaktifkannya kembali."
)


def deactivate_user(user):
    """
    Deactivates `user` on their own request, from the web page or the app.
    Logging in again with SSO UI reactivates the account.
    """
    from .models import Profile

    profile, _ = Profile.objects.get_or_create(user=user)
    profile.deactivated_at = timezone.now()
    profile.save(update_fields=["deactivated_at"])
    # is_active=False juga mengakhiri sesi di perangkat lain dan dikenali filter
    # `pemilik__is_active=True` yang sudah dipakai modul katalog
    user.is_active = False
    user.save(update_fields=["is_active"])


def _display_name(user):
    profile = getattr(user, "profile", None)
    return profile.full_name if profile and profile.full_name else user.username


def get_blocking_transactions(user):
    """
    Daftar transaksi berjalan yang MENGHALANGI penonaktifan akun `user`.
    List kosong = boleh dinonaktifkan. Tiap item: {"label": "...", "status": "..."}.

    Yang dianggap berjalan: pesanan berstatus WAITING (menunggu pembayaran) dan
    CONFIRMED (sudah terkonfirmasi, belum selesai), baik sebagai peminjam maupun pemilik.
    WAITING dibatalkan otomatis setelah 30 menit. CONFIRMED menunggu konfirmasi
    pengembalian dari pemilik, termasuk jika jadwal pinjam sudah berakhir.
    """
    # Import di dalam fungsi untuk menghindari import melingkar antar-app
    from transaksi.models import Pesanan
    from transaksi.services import maintain_orders

    maintain_orders()  # rapikan dulu pesanan yang sudah kedaluwarsa

    orders = (
        Pesanan.objects
        .filter(
            Q(peminjam=user) | Q(pemilik=user),
            status__in=(Pesanan.Status.WAITING, Pesanan.Status.CONFIRMED),
        )
        .select_related("peminjam", "pemilik")
    )

    items = []
    for order in orders:
        nama = order.nama_barang or "barang"
        menunggu = order.status == Pesanan.Status.WAITING
        if order.peminjam_id == user.id:
            owner = _display_name(order.pemilik)
            label = (
                f"Pesananmu untuk {nama} dari {owner} menunggu pembayaran"
                if menunggu else
                f"Kamu punya pesanan terkonfirmasi: {nama} dari {owner}"
            )
        else:
            borrower = _display_name(order.peminjam)
            label = (
                f"{nama} milikmu sedang dipesan {borrower} (menunggu pembayaran)"
                if menunggu else
                f"{nama} milikmu sudah dipesan {borrower} (terkonfirmasi)"
            )
        items.append({"label": label, "status": order.get_status_display()})
    return items
