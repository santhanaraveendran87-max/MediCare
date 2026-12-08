from datetime import timedelta

from django.db.models import F, ProtectedError
from django.shortcuts import get_object_or_404
from django.utils import timezone
from django_filters.rest_framework import DjangoFilterBackend
from drf_spectacular.utils import extend_schema
from rest_framework import filters, generics, status
from rest_framework.exceptions import ValidationError
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from accounts.permissions import IsPharmacistOrAdmin

from .models import Medicine, Prescription, StockTransaction
from .serializers import (
    MedicineSerializer,
    PharmacyAlertsSummarySerializer,
    PrescriptionDispenseInputSerializer,
    PrescriptionDispenseResponseSerializer,
    PrescriptionSerializer,
    StockAdjustmentSerializer,
    StockAdjustmentResponseSerializer,
    StockTransactionSerializer,
)
from .services import adjust_medicine_stock, dispense_prescription


def _parse_non_negative_int(raw_value, default, param_name):
    if raw_value is None:
        return default
    try:
        parsed = int(raw_value)
    except (TypeError, ValueError):
        raise ValidationError({param_name: f"'{param_name}' must be a non-negative integer."})
    if parsed < 0:
        raise ValidationError({param_name: f"'{param_name}' cannot be negative."})
    return parsed


class MedicineListCreateView(generics.ListCreateAPIView):
    queryset = Medicine.objects.all().order_by("id")
    serializer_class = MedicineSerializer
    permission_classes = [IsAuthenticated, IsPharmacistOrAdmin]
    filter_backends = [DjangoFilterBackend, filters.SearchFilter, filters.OrderingFilter]
    filterset_fields = ["manufacturer"]
    search_fields = ["name", "manufacturer", "batch_number", "description"]
    ordering_fields = ["id", "name", "price", "stock_quantity", "expiry_date", "created_at"]


class MedicineDetailView(generics.RetrieveUpdateDestroyAPIView):
    queryset = Medicine.objects.all()
    serializer_class = MedicineSerializer
    permission_classes = [IsAuthenticated, IsPharmacistOrAdmin]

    def destroy(self, request, *args, **kwargs):
        instance = self.get_object()
        try:
            self.perform_destroy(instance)
        except ProtectedError:
            return Response(
                {
                    "detail": (
                        "Cannot delete this medicine because it is referenced by "
                        "existing prescriptions."
                    )
                },
                status=status.HTTP_400_BAD_REQUEST,
            )
        return Response(status=status.HTTP_204_NO_CONTENT)


class MedicineStockManageView(APIView):
    permission_classes = [IsAuthenticated, IsPharmacistOrAdmin]

    @extend_schema(
        request=StockAdjustmentSerializer,
        responses=StockAdjustmentResponseSerializer,
    )
    def post(self, request, pk):
        medicine = get_object_or_404(Medicine, pk=pk)
        input_serializer = StockAdjustmentSerializer(data=request.data)
        input_serializer.is_valid(raise_exception=True)

        updated_medicine, stock_tx = adjust_medicine_stock(
            medicine_id=medicine.pk,
            pharmacist=request.user,
            action=input_serializer.validated_data["action"],
            quantity=input_serializer.validated_data["quantity"],
            notes=input_serializer.validated_data.get("notes", ""),
        )

        return Response(
            {
                "medicine": MedicineSerializer(updated_medicine).data,
                "transaction": StockTransactionSerializer(stock_tx).data,
            },
            status=status.HTTP_200_OK,
        )


class StockTransactionListView(generics.ListAPIView):
    queryset = StockTransaction.objects.select_related("medicine", "pharmacist").all()
    serializer_class = StockTransactionSerializer
    permission_classes = [IsAuthenticated, IsPharmacistOrAdmin]
    filter_backends = [DjangoFilterBackend, filters.SearchFilter, filters.OrderingFilter]
    filterset_fields = ["medicine", "transaction_type", "pharmacist"]
    search_fields = ["medicine__name", "notes"]
    ordering_fields = ["id", "created_at", "quantity_changed"]


class LowStockMedicineView(generics.ListAPIView):
    serializer_class = MedicineSerializer
    permission_classes = [IsAuthenticated, IsPharmacistOrAdmin]

    def get_queryset(self):
        raw_threshold = self.request.query_params.get("threshold")
        if raw_threshold is not None:
            threshold = _parse_non_negative_int(raw_threshold, 10, "threshold")
            return Medicine.objects.filter(stock_quantity__lte=threshold).order_by(
                "stock_quantity", "id"
            )
        return Medicine.objects.filter(stock_quantity__lte=F("low_stock_threshold")).order_by(
            "stock_quantity", "id"
        )


class ExpiringMedicineView(generics.ListAPIView):
    serializer_class = MedicineSerializer
    permission_classes = [IsAuthenticated, IsPharmacistOrAdmin]

    def get_queryset(self):
        days = _parse_non_negative_int(
            self.request.query_params.get("days"),
            30,
            "days",
        )
        today = timezone.localdate()
        expiry_limit = today + timedelta(days=days)
        return Medicine.objects.filter(
            expiry_date__gte=today,
            expiry_date__lte=expiry_limit,
        ).order_by("expiry_date", "id")


class ExpiredMedicineView(generics.ListAPIView):
    serializer_class = MedicineSerializer
    permission_classes = [IsAuthenticated, IsPharmacistOrAdmin]

    def get_queryset(self):
        today = timezone.localdate()
        return Medicine.objects.filter(expiry_date__lt=today).order_by("expiry_date", "id")


class PharmacyAlertsSummaryView(APIView):
    permission_classes = [IsAuthenticated, IsPharmacistOrAdmin]

    @extend_schema(responses=PharmacyAlertsSummarySerializer)
    def get(self, request):
        days = _parse_non_negative_int(request.query_params.get("days"), 30, "days")
        today = timezone.localdate()
        expiry_limit = today + timedelta(days=days)

        low_stock_qs = Medicine.objects.filter(
            stock_quantity__lte=F("low_stock_threshold")
        ).order_by("stock_quantity", "id")
        out_of_stock_count = Medicine.objects.filter(stock_quantity=0).count()
        expiring_qs = Medicine.objects.filter(
            expiry_date__gte=today,
            expiry_date__lte=expiry_limit,
        ).order_by("expiry_date", "id")
        expired_qs = Medicine.objects.filter(expiry_date__lt=today).order_by("expiry_date", "id")
        pending_prescriptions_count = Prescription.objects.filter(
            status=Prescription.Status.PENDING
        ).count()

        return Response(
            {
                "window_days": days,
                "summary": {
                    "low_stock_count": low_stock_qs.count(),
                    "out_of_stock_count": out_of_stock_count,
                    "expiring_soon_count": expiring_qs.count(),
                    "expired_count": expired_qs.count(),
                    "pending_prescriptions_count": pending_prescriptions_count,
                },
                "low_stock_medicines": MedicineSerializer(low_stock_qs, many=True).data,
                "expiring_medicines": MedicineSerializer(expiring_qs, many=True).data,
                "expired_medicines": MedicineSerializer(expired_qs, many=True).data,
            },
            status=status.HTTP_200_OK,
        )


class PrescriptionListCreateView(generics.ListCreateAPIView):
    queryset = (
        Prescription.objects.select_related("patient", "doctor", "dispensed_by")
        .prefetch_related("items__medicine")
        .all()
    )
    serializer_class = PrescriptionSerializer
    permission_classes = [IsAuthenticated, IsPharmacistOrAdmin]
    filter_backends = [DjangoFilterBackend, filters.SearchFilter, filters.OrderingFilter]
    filterset_fields = ["status", "patient", "doctor"]
    search_fields = ["patient_name", "doctor_name", "notes"]
    ordering_fields = ["id", "created_at", "dispensed_at", "status"]


class PrescriptionDetailView(generics.RetrieveUpdateDestroyAPIView):
    queryset = (
        Prescription.objects.select_related("patient", "doctor", "dispensed_by")
        .prefetch_related("items__medicine")
        .all()
    )
    serializer_class = PrescriptionSerializer
    permission_classes = [IsAuthenticated, IsPharmacistOrAdmin]

    def destroy(self, request, *args, **kwargs):
        instance = self.get_object()
        if instance.status == Prescription.Status.DISPENSED:
            return Response(
                {"detail": "Dispensed prescriptions cannot be deleted."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        return super().destroy(request, *args, **kwargs)


class PrescriptionDispenseView(APIView):
    permission_classes = [IsAuthenticated, IsPharmacistOrAdmin]

    @extend_schema(
        request=PrescriptionDispenseInputSerializer,
        responses=PrescriptionDispenseResponseSerializer,
    )
    def post(self, request, pk):
        prescription = get_object_or_404(Prescription, pk=pk)
        input_serializer = PrescriptionDispenseInputSerializer(data=request.data)
        input_serializer.is_valid(raise_exception=True)

        dispensed_prescription, low_stock_warnings = dispense_prescription(
            prescription_id=prescription.pk,
            pharmacist=request.user,
            notes=input_serializer.validated_data.get("notes", ""),
        )

        refreshed = (
            Prescription.objects.select_related("patient", "doctor", "dispensed_by")
            .prefetch_related("items__medicine")
            .get(pk=dispensed_prescription.pk)
        )

        return Response(
            {
                "message": f"Prescription #{refreshed.pk} dispensed successfully.",
                "prescription": PrescriptionSerializer(refreshed).data,
                "low_stock_warnings": low_stock_warnings,
            },
            status=status.HTTP_200_OK,
        )
