from django.conf import settings
from django_filters.rest_framework import DjangoFilterBackend
from drf_spectacular.utils import extend_schema
from rest_framework import filters, generics, status
from rest_framework.permissions import BasePermission, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from accounts.permissions import HasRolePermission, is_approved_active_user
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
    PaymentCreateSerializer,
    PaymentReadSerializer,
)
from .services import record_payment, void_invoice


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
    ).prefetch_related("items", "payments__received_by")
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
        "received_by",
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
