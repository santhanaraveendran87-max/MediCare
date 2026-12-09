from html import escape

from django.http import HttpResponse
from django.shortcuts import get_object_or_404
from django_filters.rest_framework import DjangoFilterBackend
from drf_spectacular.utils import extend_schema
from rest_framework import filters, generics, status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from accounts.permissions import IsPharmacist

from .models import Invoice, Payment
from .serializers import (
    InvoiceGenerateSerializer,
    InvoiceSerializer,
    PaymentSerializer,
    RecordPaymentResponseSerializer,
    RecordPaymentSerializer,
)
from .services import generate_pharmacy_invoice, record_invoice_payment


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
