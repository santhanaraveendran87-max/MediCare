from rest_framework import generics, status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView
from drf_spectacular.utils import extend_schema

from accounts.permissions import HasRolePermission
from appointments.models import Appointment
from common.pagination import StandardPagination
from laboratory.models import LabOrder
from prescriptions.models import ClinicalPrescription

from .models import Consultation
from .serializers import (
    ConsultationInputSerializer,
    ConsultationSerializer,
    PatientMedicalHistoryResponseSerializer,
)
from .services import complete_consultation, create_consultation, update_consultation


class ConsultationCreateAPIView(APIView):
    permission_classes = [IsAuthenticated, HasRolePermission]
    required_permissions = {"POST": ("consultations", "create")}

    @extend_schema(
        request=ConsultationInputSerializer,
        responses={201: ConsultationSerializer},
    )
    def post(self, request, appointment_id):
        serializer = ConsultationInputSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        consultation = create_consultation(appointment_id=appointment_id, actor=request.user, **serializer.validated_data)
        return Response(ConsultationSerializer(consultation).data, status=status.HTTP_201_CREATED)


def _visible_consultations(user):
    queryset = Consultation.objects.select_related("appointment__patient__user", "appointment__doctor__user")
    if user.is_superuser:
        return queryset
    if hasattr(user, "doctor_profile"):
        return queryset.filter(appointment__doctor__user=user)
    if hasattr(user, "patient_profile"):
        return queryset.filter(appointment__patient__user=user)
    return queryset.none()


class ConsultationDetailAPIView(generics.RetrieveUpdateAPIView):
    serializer_class = ConsultationSerializer
    permission_classes = [IsAuthenticated, HasRolePermission]
    required_permissions = {"GET": ("consultations", "view"), "PATCH": ("consultations", "update"), "PUT": ("consultations", "update")}

    def get_queryset(self):
        return _visible_consultations(self.request.user)

    def update(self, request, *args, **kwargs):
        consultation = self.get_object()
        serializer = ConsultationInputSerializer(data=request.data, partial=kwargs.pop("partial", False))
        serializer.is_valid(raise_exception=True)
        consultation = update_consultation(consultation_id=consultation.pk, actor=request.user, data=serializer.validated_data)
        return Response(ConsultationSerializer(consultation).data)


class ConsultationCompleteAPIView(APIView):
    permission_classes = [IsAuthenticated, HasRolePermission]
    required_permissions = {"POST": ("consultations", "complete")}

    @extend_schema(request=None, responses=ConsultationSerializer)
    def post(self, request, pk):
        consultation = complete_consultation(consultation_id=pk, actor=request.user)
        return Response(ConsultationSerializer(consultation).data)


class PatientMedicalHistoryAPIView(APIView):
    permission_classes = [IsAuthenticated, HasRolePermission]
    required_permissions = {"GET": ("consultations", "history_view")}

    @extend_schema(responses=PatientMedicalHistoryResponseSerializer)
    def get(self, request, patient_id):
        patient_profile = getattr(request.user, "patient_profile", None)
        doctor_profile = getattr(request.user, "doctor_profile", None)
        if not request.user.is_superuser:
            if patient_profile is not None and patient_profile.pk != patient_id:
                return Response({"detail": "You cannot access another patient's history."}, status=403)
            if patient_profile is None and doctor_profile is None:
                return Response({"detail": "You are not authorized to view this history."}, status=403)

        consultations = _visible_consultations(request.user).filter(appointment__patient_id=patient_id)
        appointments = Appointment.objects.filter(patient_id=patient_id)
        prescriptions = ClinicalPrescription.objects.filter(
            prescription__patient__patient_profile__pk=patient_id
        ).select_related("prescription")
        lab_orders = LabOrder.objects.filter(consultation__appointment__patient_id=patient_id)
        if doctor_profile is not None:
            appointments = appointments.filter(doctor=doctor_profile)
            prescriptions = prescriptions.filter(prescription__doctor=request.user)
            lab_orders = lab_orders.filter(consultation__appointment__doctor=doctor_profile)

        events = []
        for item in appointments:
            events.append({"type": "appointment", "id": item.pk, "date": item.date, "status": item.status})
        for item in consultations:
            events.append({"type": "consultation", "id": item.pk, "date": item.created_at.date(), "symptoms": item.symptoms, "diagnosis": item.diagnosis, "notes": item.notes})
        for item in prescriptions:
            events.append({"type": "prescription", "id": item.prescription_id, "date": item.prescription.created_at.date(), "status": item.prescription.status})
        for item in lab_orders:
            events.append({"type": "laboratory_order", "id": item.pk, "date": item.ordered_at.date(), "status": item.status, "report_available": item.report_available})
        events.sort(key=lambda event: event["date"], reverse=True)
        paginator = StandardPagination()
        page = paginator.paginate_queryset(events, request, view=self)
        return paginator.get_paginated_response(page)
