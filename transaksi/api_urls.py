from django.urls import path

from .api_views import OrderAction, OrderCollection, OrderDetail

app_name = "transaksi_api"
urlpatterns = [
    path("pesanan/", OrderCollection.as_view(), name="list"),
    path("pesanan/<uuid:pk>/", OrderDetail.as_view(), name="detail"),
    *[
        path(f"pesanan/<uuid:pk>/{action}/", OrderAction.as_view(action=action), name=action)
        for action in ("submit", "cancel", "receive", "return", "pay", "check-payment", "review")
    ],
]
