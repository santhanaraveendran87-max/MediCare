from django.urls import path

from .views import (
    InvoiceDetailAPIView,
    InvoiceListCreateAPIView,
    InvoicePayAPIView,
    InvoiceVoidAPIView,
    PaymentDetailAPIView,
    PaymentListCreateAPIView,
)


urlpatterns = [
    path(
        "billing/invoices/",
        InvoiceListCreateAPIView.as_view(),
        name="billing-invoice-list-create",
    ),
    path(
        "billing/invoices/<int:pk>/",
        InvoiceDetailAPIView.as_view(),
        name="billing-invoice-detail",
    ),
    path(
        "billing/invoices/<int:pk>/pay/",
        InvoicePayAPIView.as_view(),
        name="billing-invoice-pay",
    ),
    path(
        "billing/invoices/<int:pk>/void/",
        InvoiceVoidAPIView.as_view(),
        name="billing-invoice-void",
    ),
    path(
        "billing/payments/",
        PaymentListCreateAPIView.as_view(),
        name="billing-payment-list-create",
    ),
    path(
        "billing/payments/<int:pk>/",
        PaymentDetailAPIView.as_view(),
        name="billing-payment-detail",
    ),
]
