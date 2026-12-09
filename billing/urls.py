from django.urls import path

from .views import (
    AppointmentInvoiceCreateAPIView,
    InvoiceDetailAPIView,
    InvoiceDetailView,
    InvoiceDownloadView,
    InvoiceGenerateView,
    InvoiceListCreateAPIView,
    InvoiceListCreateView,
    InvoicePayAPIView,
    InvoicePaymentView,
    InvoiceVoidAPIView,
    PaymentDetailAPIView,
    PaymentListCreateAPIView,
    PaymentListView,
)

urlpatterns = [
    path(
        "appointments/<int:appointment_id>/invoice/",
        AppointmentInvoiceCreateAPIView.as_view(),
        name="appointment-invoice-create",
    ),
    path("invoices/", InvoiceListCreateAPIView.as_view(), name="invoice-list"),
    path(
        "invoices/<int:pk>/",
        InvoiceDetailAPIView.as_view(),
        name="invoice-detail-api",
    ),
    path(
        "invoices/<int:pk>/pay/",
        InvoicePayAPIView.as_view(),
        name="invoice-pay-api",
    ),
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
    path(
        "billing/receptionist/invoices/",
        InvoiceListCreateAPIView.as_view(),
        name="billing-invoice-list-create",
    ),
    path(
        "billing/receptionist/invoices/<int:pk>/",
        InvoiceDetailAPIView.as_view(),
        name="billing-invoice-detail",
    ),
    path(
        "billing/receptionist/invoices/<int:pk>/pay/",
        InvoicePayAPIView.as_view(),
        name="billing-invoice-pay",
    ),
    path(
        "billing/receptionist/invoices/<int:pk>/void/",
        InvoiceVoidAPIView.as_view(),
        name="billing-invoice-void",
    ),
    path(
        "billing/receptionist/payments/",
        PaymentListCreateAPIView.as_view(),
        name="billing-payment-list-create",
    ),
    path(
        "billing/receptionist/payments/<int:pk>/",
        PaymentDetailAPIView.as_view(),
        name="billing-payment-detail",
    ),
]
