from html import escape

from django.conf import settings
from django.http import HttpResponse
from django.shortcuts import get_object_or_404
from django_filters.rest_framework import DjangoFilterBackend
from drf_spectacular.utils import OpenApiResponse, OpenApiTypes, extend_schema
from rest_framework import filters, generics, status
from rest_framework.permissions import BasePermission, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from accounts.permissions import (
    HasRolePermission,
    IsPharmacist,
    is_approved_active_user,
)
from appointments.permissions import has_any_role_permission
from common.clinical_dev import (
    ClinicalDevModeMixin,
    get_local_development_receptionist,
)
from common.pagination import StandardPagination

from .filters import InvoiceFilter, PaymentFilter
from .models import Invoice, Payment
from .serializers import (
    InvoiceCreateSerializer,
    InvoicePaySerializer,
    InvoiceReadSerializer,
    InvoiceGenerateSerializer,
    InvoiceSerializer,
    PaymentCreateSerializer,
    PaymentReadSerializer,
    PaymentSerializer,
    RecordPaymentResponseSerializer,
    RecordPaymentSerializer,
)
from .services import (
    create_invoice,
    generate_pharmacy_invoice,
    record_invoice_payment,
    record_payment,
    void_invoice,
)


def _invoice_base_queryset():
    return (
        Invoice.objects.select_related(
            "patient",
            "patient__user",
            "patient_user",
            "appointment",
            "appointment__doctor__user",
            "prescription",
            "created_by",
        )
        .prefetch_related("items__medicine", "payments__recorded_by")
        .all()
    )


def _render_printable_invoice_html(invoice):
    serializer_data = InvoiceSerializer(invoice).data
    rows_html = "".join(
        f"""
        <tr>
            <td>{escape(str(item["medicine_name"]))}</td>
            <td>{escape(str(item["manufacturer"]))}</td>
            <td style="text-align:right;">{item["quantity"]}</td>
            <td style="text-align:right;">&#8377;{escape(str(item["unit_price"]))}</td>
            <td style="text-align:right;">&#8377;{escape(str(item["total_price"]))}</td>
        </tr>
        """
        for item in serializer_data["items"]
    )
    patient_id_text = (
        str(serializer_data["patient_id"])
        if serializer_data["patient_id"] is not None
        else "N/A"
    )
    prescription_id_text = (
        str(serializer_data["prescription"])
        if serializer_data["prescription"] is not None
        else "N/A"
    )
    payment_rows = "".join(
        f"<li>{escape(p['payment_method'].upper())} &mdash; &#8377;{escape(str(p['amount']))} "
        f"({escape(str(p['paid_at']))})</li>"
        for p in serializer_data["payments"]
    )
    payment_section = f"<ul>{payment_rows}</ul>" if payment_rows else "<p>No payments recorded.</p>"

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<title>Invoice {escape(serializer_data["invoice_number"])}</title>
<style>
  body {{ font-family: Arial, sans-serif; margin: 32px; color: #222; }}
  .header {{ display: flex; justify-content: space-between; border-bottom: 2px solid #222; padding-bottom: 12px; }}
  .meta {{ margin: 18px 0; line-height: 1.6; }}
  table {{ width: 100%; border-collapse: collapse; margin-top: 16px; }}
  th, td {{ border: 1px solid #ccc; padding: 8px 10px; }}
  th {{ background: #f4f6f8; text-align: left; }}
  .totals {{ margin-top: 16px; width: 320px; margin-left: auto; }}
  .totals div {{ display: flex; justify-content: space-between; padding: 4px 0; }}
  .grand {{ font-weight: bold; font-size: 1.1em; border-top: 2px solid #222; padding-top: 8px; }}
  @media print {{ .no-print {{ display: none; }} }}
</style>
</head>
<body>
  <div class="header">
    <div>
      <h1>MediCare Pharmacy</h1>
      <div>Official Medicine Invoice</div>
    </div>
    <div style="text-align:right;">
      <div><strong>Invoice #:</strong> {escape(serializer_data["invoice_number"])}</div>
      <div><strong>Date:</strong> {escape(str(serializer_data["invoice_date"]))}</div>
      <div><strong>Status:</strong> {escape(serializer_data["payment_status"].upper())}</div>
    </div>
  </div>
  <div class="meta">
    <div><strong>Patient Name:</strong> {escape(serializer_data["patient_name"])}</div>
    <div><strong>Patient ID:</strong> {escape(patient_id_text)}</div>
    <div><strong>Prescription ID:</strong> {escape(prescription_id_text)}</div>
    <div><strong>Doctor:</strong> {escape(serializer_data["doctor_name"] or "N/A")}</div>
  </div>
  <table>
    <thead>
      <tr>
        <th>Medicine</th>
        <th>Manufacturer</th>
        <th style="text-align:right;">Quantity</th>
        <th style="text-align:right;">Unit Price</th>
        <th style="text-align:right;">Total</th>
      </tr>
    </thead>
    <tbody>
      {rows_html}
    </tbody>
  </table>
  <div class="totals">
    <div><span>Subtotal</span><span>&#8377;{escape(str(serializer_data["subtotal"]))}</span></div>
    <div><span>Tax</span><span>&#8377;{escape(str(serializer_data["tax_amount"]))}</span></div>
    <div><span>Discount</span><span>-&#8377;{escape(str(serializer_data["discount_amount"]))}</span></div>
    <div class="grand"><span>Grand Total</span><span>&#8377;{escape(str(serializer_data["grand_total"]))}</span></div>
  </div>
  <div style="margin-top:24px;">
    <h3>Payment Details</h3>
    {payment_section}
  </div>
  <button class="no-print" onclick="window.print()" style="margin-top:20px;padding:8px 16px;">Print / Save PDF</button>
</body>
</html>"""


def _create_invoice_from_request(request):
    serializer = InvoiceGenerateSerializer(data=request.data)
    serializer.is_valid(raise_exception=True)

    invoice = generate_pharmacy_invoice(
        prescription_id=serializer.validated_data["prescription"].pk,
        pharmacist=request.user,
        tax_amount=serializer.validated_data.get("tax_amount", 0),
        discount_amount=serializer.validated_data.get("discount_amount", 0),
        notes=serializer.validated_data.get("notes", ""),
    )
    refreshed = _invoice_base_queryset().get(pk=invoice.pk)
    return Response(InvoiceSerializer(refreshed).data, status=status.HTTP_201_CREATED)


class InvoiceListCreateView(generics.ListCreateAPIView):
    permission_classes = [IsAuthenticated, IsPharmacist]
    filter_backends = [DjangoFilterBackend, filters.SearchFilter, filters.OrderingFilter]
    filterset_fields = ["status", "payment_status", "patient", "prescription"]
    search_fields = ["invoice_number", "patient_name", "notes"]
    ordering_fields = ["id", "issued_at", "paid_at", "amount", "payment_status"]

    def get_serializer_class(self):
        if self.request.method == "POST":
            return InvoiceGenerateSerializer
        return InvoiceSerializer

    def get_queryset(self):
        return _invoice_base_queryset()

    @extend_schema(
        request=InvoiceGenerateSerializer,
        responses=InvoiceSerializer,
    )
    def create(self, request, *args, **kwargs):
        return _create_invoice_from_request(request)


class InvoiceGenerateView(APIView):
    permission_classes = [IsAuthenticated, IsPharmacist]

    @extend_schema(
        request=InvoiceGenerateSerializer,
        responses=InvoiceSerializer,
    )
    def post(self, request):
        return _create_invoice_from_request(request)


class InvoiceDetailView(generics.RetrieveUpdateDestroyAPIView):
    serializer_class = InvoiceSerializer
    permission_classes = [IsAuthenticated, IsPharmacist]

    def get_queryset(self):
        return _invoice_base_queryset()

    def destroy(self, request, *args, **kwargs):
        instance = self.get_object()
        if instance.is_paid:
            return Response(
                {"detail": "Paid invoices cannot be edited or deleted."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        return super().destroy(request, *args, **kwargs)


class InvoiceDownloadView(APIView):
    permission_classes = [IsAuthenticated, IsPharmacist]

    @extend_schema(
        responses={
            (200, "text/html"): OpenApiResponse(response=OpenApiTypes.STR),
        },
    )
    def get(self, request, pk):
        invoice = get_object_or_404(_invoice_base_queryset(), pk=pk)
        html_content = _render_printable_invoice_html(invoice)
        response = HttpResponse(html_content, content_type="text/html; charset=utf-8")
        if request.query_params.get("download", "").lower() in {"1", "true", "yes"}:
            response["Content-Disposition"] = (
                f'attachment; filename="{invoice.invoice_number}.html"'
            )
        return response


class InvoicePaymentView(APIView):
    permission_classes = [IsAuthenticated, IsPharmacist]

    @extend_schema(
        request=RecordPaymentSerializer,
        responses=RecordPaymentResponseSerializer,
    )
    def post(self, request, pk):
        invoice = get_object_or_404(Invoice, pk=pk)
        serializer = RecordPaymentSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        updated_invoice, payment = record_invoice_payment(
            invoice_id=invoice.pk,
            recorded_by=request.user,
            payment_method=serializer.validated_data["payment_method"],
            amount=serializer.validated_data.get("amount"),
            transaction_reference=serializer.validated_data.get("transaction_reference", ""),
            notes=serializer.validated_data.get("notes", ""),
        )
        refreshed = _invoice_base_queryset().get(pk=updated_invoice.pk)
        return Response(
            {
                "message": f"Payment recorded for invoice {refreshed.invoice_number}.",
                "invoice": InvoiceSerializer(refreshed).data,
                "payment": PaymentSerializer(payment).data,
            },
            status=status.HTTP_200_OK,
        )


class PaymentListView(generics.ListAPIView):
    queryset = Payment.objects.select_related("invoice", "recorded_by").all()
    serializer_class = PaymentSerializer
    permission_classes = [IsAuthenticated, IsPharmacist]
    filter_backends = [DjangoFilterBackend, filters.SearchFilter, filters.OrderingFilter]
    filterset_fields = ["invoice", "payment_method"]
    search_fields = ["invoice__invoice_number", "transaction_reference", "notes"]
    ordering_fields = ["id", "paid_at", "amount"]
class BillingDevModeMixin(ClinicalDevModeMixin):
    clinical_dev_requires_user = True

    @property
    def clinical_dev_mode(self):
        return (
            settings.DEBUG
            and self._local_development_request
            and settings.RECEPTIONIST_API_TEST_MODE
        )

    def get_development_user(self, request):
        if settings.RECEPTIONIST_API_TEST_MODE:
            return get_local_development_receptionist(request)
        return super().get_development_user(request)


class CanViewBilling(BasePermission):
    message = "Your role does not have permission to view billing records."

    def has_permission(self, request, view):
        user = request.user
        if not is_approved_active_user(user):
            return False
        if user.is_superuser:
            return True
        if getattr(user, "patient_profile", None) is not None:
            return True
        return has_any_role_permission(
            user,
            ("billing", "view"),
            ("billing", "view_all"),
        )


def _invoices_visible_to(user):
    base = Invoice.objects.select_related(
        "patient__user",
        "appointment",
    ).prefetch_related("items", "payments__recorded_by")
    if user.is_superuser or has_any_role_permission(
        user,
        ("billing", "view"),
        ("billing", "view_all"),
    ):
        return base
    patient = getattr(user, "patient_profile", None)
    if patient is not None:
        return base.filter(patient=patient)
    return base.none()


def _payments_visible_to(user):
    base = Payment.objects.select_related(
        "invoice__patient__user",
        "recorded_by",
    )
    if user.is_superuser or has_any_role_permission(
        user,
        ("billing", "view"),
        ("billing", "view_all"),
        ("billing", "record_payment"),
    ):
        return base
    patient = getattr(user, "patient_profile", None)
    if patient is not None:
        return base.filter(invoice__patient=patient)
    return base.none()


class InvoiceListCreateAPIView(BillingDevModeMixin, generics.ListCreateAPIView):
    pagination_class = StandardPagination
    filter_backends = [
        DjangoFilterBackend,
        filters.SearchFilter,
        filters.OrderingFilter,
    ]
    filterset_class = InvoiceFilter
    search_fields = [
        "invoice_number",
        "patient__user__first_name",
        "patient__user__last_name",
        "patient__user__email",
        "patient__user__phone",
    ]
    ordering_fields = ["id", "issued_at", "paid_at", "amount", "status"]
    ordering = ["-issued_at", "-id"]
    required_permissions = {
        "POST": ("billing", "create"),
    }

    def get_permissions(self):
        if self.request.method == "POST":
            return [IsAuthenticated(), HasRolePermission()]
        return [IsAuthenticated(), CanViewBilling()]

    def get_queryset(self):
        return _invoices_visible_to(self.request.user)

    def get_serializer_class(self):
        if self.request.method == "POST":
            return InvoiceCreateSerializer
        return InvoiceReadSerializer

    def create(self, request, *args, **kwargs):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        invoice = serializer.save()
        return Response(
            InvoiceReadSerializer(
                invoice,
                context=self.get_serializer_context(),
            ).data,
            status=status.HTTP_201_CREATED,
        )


class AppointmentInvoiceCreateAPIView(InvoiceListCreateAPIView):
    http_method_names = ["post", "options"]

    def create(self, request, *args, **kwargs):
        appointment_id = kwargs["appointment_id"]
        supplied_appointment = request.data.get("appointment")
        if (
            supplied_appointment is not None
            and str(supplied_appointment) != str(appointment_id)
        ):
            raise ValidationError({
                "appointment": "The appointment ID must match the request path."
            })
        data = request.data.copy()
        data["appointment"] = appointment_id
        serializer = InvoiceCreateSerializer(
            data=data,
            context=self.get_serializer_context(),
        )
        serializer.is_valid(raise_exception=True)
        invoice = serializer.save()
        return Response(
            InvoiceReadSerializer(
                invoice,
                context=self.get_serializer_context(),
            ).data,
            status=status.HTTP_201_CREATED,
        )


class InvoiceDetailAPIView(BillingDevModeMixin, generics.RetrieveAPIView):
    serializer_class = InvoiceReadSerializer
    permission_classes = [IsAuthenticated, CanViewBilling]

    def get_queryset(self):
        return _invoices_visible_to(self.request.user)


class InvoicePayAPIView(BillingDevModeMixin, APIView):
    permission_classes = [IsAuthenticated, HasRolePermission]
    serializer_class = InvoicePaySerializer
    required_permissions = {
        "POST": ("billing", "record_payment"),
    }

    @extend_schema(
        request=InvoicePaySerializer,
        responses={201: PaymentReadSerializer},
        description="Record a payment for an issued invoice and mark it paid.",
    )
    def post(self, request, pk):
        serializer = InvoicePaySerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        payment = record_payment(
            invoice_id=pk,
            actor=request.user,
            **serializer.validated_data,
        )
        return Response(
            PaymentReadSerializer(payment).data,
            status=status.HTTP_201_CREATED,
        )


class InvoiceVoidAPIView(BillingDevModeMixin, APIView):
    permission_classes = [IsAuthenticated, HasRolePermission]
    serializer_class = InvoiceReadSerializer
    required_permissions = {
        "POST": ("billing", "update"),
    }

    @extend_schema(
        request=None,
        responses={200: InvoiceReadSerializer},
        description="Void an unpaid (issued) invoice.",
    )
    def post(self, request, pk):
        invoice = void_invoice(invoice_id=pk, actor=request.user)
        return Response(InvoiceReadSerializer(invoice).data)


class PaymentListCreateAPIView(BillingDevModeMixin, generics.ListCreateAPIView):
    pagination_class = StandardPagination
    filter_backends = [
        DjangoFilterBackend,
        filters.SearchFilter,
        filters.OrderingFilter,
    ]
    filterset_class = PaymentFilter
    search_fields = [
        "invoice__invoice_number",
        "transaction_reference",
        "invoice__patient__user__first_name",
        "invoice__patient__user__last_name",
    ]
    ordering_fields = ["id", "paid_at", "amount", "payment_method"]
    ordering = ["-paid_at", "-id"]
    required_permissions = {
        "POST": ("billing", "record_payment"),
    }

    def get_permissions(self):
        if self.request.method == "POST":
            return [IsAuthenticated(), HasRolePermission()]
        return [IsAuthenticated(), CanViewBilling()]

    def get_queryset(self):
        return _payments_visible_to(self.request.user)

    def get_serializer_class(self):
        if self.request.method == "POST":
            return PaymentCreateSerializer
        return PaymentReadSerializer

    def create(self, request, *args, **kwargs):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        payment = serializer.save()
        return Response(
            PaymentReadSerializer(
                payment,
                context=self.get_serializer_context(),
            ).data,
            status=status.HTTP_201_CREATED,
        )


class PaymentDetailAPIView(BillingDevModeMixin, generics.RetrieveAPIView):
    serializer_class = PaymentReadSerializer
    permission_classes = [IsAuthenticated, CanViewBilling]

    def get_queryset(self):
        return _payments_visible_to(self.request.user)
