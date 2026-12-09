from django.urls import path

from .views import (
    InvoiceDetailView,
    InvoiceDownloadView,
    InvoiceGenerateView,
    InvoiceListCreateView,
    InvoicePaymentView,
    PaymentListView,
)

urlpatterns = [
    path("billing/invoices/", InvoiceListCreateView.as_view(), name="invoice-list-create"),
    path("billing/invoices/generate/", InvoiceGenerateView.as_view(), name="invoice-generate"),
    path("billing/invoices/<int:pk>/", InvoiceDetailView.as_view(), name="invoice-detail"),
    path(
        "billing/invoices/<int:pk>/download/",
        InvoiceDownloadView.as_view(),
        name="invoice-download",
    ),
    path(
        "billing/invoices/<int:pk>/pay/",
        InvoicePaymentView.as_view(),
        name="invoice-pay",
    ),
    path("billing/payments/", PaymentListView.as_view(), name="payment-list"),
]
