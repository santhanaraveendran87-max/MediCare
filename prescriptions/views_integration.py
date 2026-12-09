from datetime import date

from django_filters.rest_framework import DjangoFilterBackend
from drf_spectacular.utils import extend_schema
from rest_framework import filters, generics, status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from accounts.permissions import IsPharmacistOrAdmin
from common.pagination import StandardPagination
from pharmacy.models import Medicine

from .models import ClinicalPrescription
from .filters import ClinicalPrescriptionFilter
from .permissions import PrescriptionIntegrationPermission
from .serializers import (
    ClinicalPrescriptionCreateSerializer,
    ClinicalPrescriptionSerializer,
    DoctorMedicineSerializer,
)
from .services.clinical_prescriptions import create_clinical_prescription


def _clinical_prescription_queryset():
    return ClinicalPrescription.objects.select_related(
        "prescription__patient",
        "prescription__doctor",
        "prescription__dispensed_by",
        "consultation__appointment",
    ).prefetch_related(
        "prescription__items__medicine",
        "prescription__items__clinical_details",
    )


def _is_pharmacy_user(user):
    return IsPharmacistOrAdmin().has_permission(
        type("Request", (), {"user": user})(),
        None,
    )


def _visible_prescriptions(user):
    queryset = _clinical_prescription_queryset()
    if user.is_superuser or _is_pharmacy_user(user):
        return queryset
    if hasattr(user, "doctor_profile"):
        return queryset.filter(prescription__doctor=user)
    if hasattr(user, "patient_profile"):
        return queryset.filter(prescription__patient=user)
    return queryset.none()


class DoctorMedicineListAPIView(generics.ListAPIView):
    serializer_class = DoctorMedicineSerializer
    permission_classes = [IsAuthenticated, PrescriptionIntegrationPermission]
    required_permissions = {"GET": ("prescriptions", "medicine_view")}
    pagination_class = StandardPagination
    filter_backends = [DjangoFilterBackend, filters.SearchFilter, filters.OrderingFilter]
    filterset_fields = ["manufacturer", "expiry_date"]
    search_fields = ["name", "description", "manufacturer", "batch_number"]
    ordering_fields = ["name", "price", "expiry_date", "stock_quantity"]

    def get_queryset(self):
        return Medicine.objects.filter(expiry_date__gte=date.today()).order_by("id")


class ClinicalPrescriptionCreateAPIView(APIView):
    permission_classes = [IsAuthenticated, PrescriptionIntegrationPermission]
    required_permissions = {"POST": ("prescriptions", "create")}

    @extend_schema(
        request=ClinicalPrescriptionCreateSerializer,
        responses={201: ClinicalPrescriptionSerializer},
    )
    def post(self, request, consultation_id):
        input_serializer = ClinicalPrescriptionCreateSerializer(data=request.data)
        input_serializer.is_valid(raise_exception=True)
        prescription = create_clinical_prescription(
            consultation_id=consultation_id,
            doctor=request.user,
            medicines=[
                {
                    "medicine_id": item["medicine"],
                    "dosage": item["dosage"],
                    "frequency": item["frequency"],
                    "duration_days": item["duration_days"],
                    "quantity": item["quantity"],
                    "instructions": item.get("instructions", ""),
                }
                for item in input_serializer.validated_data["medicines"]
            ],
            notes=input_serializer.validated_data.get("notes", ""),
        )
        clinical = _clinical_prescription_queryset().get(
            prescription_id=prescription.pk,
        )
        return Response(
            ClinicalPrescriptionSerializer(clinical).data,
            status=status.HTTP_201_CREATED,
        )


class ClinicalPrescriptionListAPIView(generics.ListAPIView):
    serializer_class = ClinicalPrescriptionSerializer
    permission_classes = [IsAuthenticated, PrescriptionIntegrationPermission]
    required_permissions = {"GET": ("prescriptions", "view")}
    pagination_class = StandardPagination
    filter_backends = [DjangoFilterBackend, filters.SearchFilter, filters.OrderingFilter]
    filterset_class = ClinicalPrescriptionFilter
    search_fields = [
        "prescription__patient_name",
        "prescription__doctor_name",
        "prescription__notes",
    ]
    ordering_fields = ["prescription__created_at", "prescription__status", "id"]
    ordering = ["-prescription__created_at", "id"]

    def get_queryset(self):
        return _visible_prescriptions(self.request.user)


class ClinicalPrescriptionDetailAPIView(generics.RetrieveAPIView):
    serializer_class = ClinicalPrescriptionSerializer
    permission_classes = [IsAuthenticated, PrescriptionIntegrationPermission]
    required_permissions = {"GET": ("prescriptions", "view")}

    def get_queryset(self):
        return _visible_prescriptions(self.request.user)


class PatientPrescriptionHistoryAPIView(generics.ListAPIView):
    queryset = ClinicalPrescription.objects.none()
    serializer_class = ClinicalPrescriptionSerializer
    permission_classes = [IsAuthenticated, PrescriptionIntegrationPermission]
    required_permissions = {"GET": ("prescriptions", "view")}
    pagination_class = StandardPagination

    def get_queryset(self):
        queryset = _clinical_prescription_queryset()
        patient_id = self.kwargs["patient_id"]
        user = self.request.user
        if user.is_superuser or _is_pharmacy_user(user):
            return queryset.filter(prescription__patient_id=patient_id).order_by(
                "-prescription__created_at", "id"
            )
        if hasattr(user, "patient_profile"):
            return queryset.filter(
                prescription__patient=user,
                prescription__patient_id=patient_id,
            ).order_by("-prescription__created_at", "id")
        if hasattr(user, "doctor_profile"):
            return queryset.filter(
                prescription__doctor=user,
                prescription__patient_id=patient_id,
            ).order_by("-prescription__created_at", "id")
        return queryset.none().order_by("-prescription__created_at", "id")
