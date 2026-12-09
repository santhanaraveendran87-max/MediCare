from django.db import IntegrityError, transaction
from django.http import FileResponse
from django_filters.rest_framework import DjangoFilterBackend
from drf_spectacular.utils import OpenApiResponse, OpenApiTypes, extend_schema
from rest_framework import generics, status
from rest_framework.exceptions import NotFound, ValidationError
from rest_framework.parsers import MultiPartParser, FormParser
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView
from rest_framework import filters
from django.utils import timezone

from accounts.permissions import HasRolePermission
from common.clinical_dev import ClinicalDevModeMixin
from common.pagination import StandardPagination
from notifications.services import notify_lab_report_ready

from .filters import LabOrderFilter
from .models import LabOrder, LabTest
from .permissions import LaboratoryOrderPermission, LaboratoryReportPermission
from .serializers import (
    LabOrderCreateSerializer,
    LabOrderBatchResponseSerializer,
    LabOrderSerializer,
    LabOrderStatusSerializer,
    LabReportUploadSerializer,
    LabTestSerializer,
)


# List and create laboratory tests
class LabTestListCreateAPIView(
    ClinicalDevModeMixin,
    generics.ListCreateAPIView
):

    queryset = LabTest.objects.all()

    serializer_class = LabTestSerializer

    pagination_class = StandardPagination
    required_permissions = {
        "GET": ("laboratory", "view"),
        "POST": ("laboratory", "create"),
    }

    # Set permissions based on request method
    def get_permissions(self):
        return [IsAuthenticated(), HasRolePermission()]


def _lab_order_queryset_for(user):
    queryset = LabOrder.objects.select_related(
        "consultation__appointment__patient__user",
        "consultation__appointment__doctor__user",
        "lab_test",
        "completed_by",
    )
    if user.is_superuser:
        return queryset
    if user.role and user.role.permissions.filter(
        module="laboratory", action="order_view_all"
    ).exists():
        return queryset
    if hasattr(user, "doctor_profile"):
        return queryset.filter(
            consultation__appointment__doctor__user=user,
        )
    if hasattr(user, "patient_profile"):
        return queryset.filter(
            consultation__appointment__patient__user=user,
        )
    return queryset.none()


class ConsultationLabOrderCreateAPIView(APIView):
    permission_classes = [IsAuthenticated, LaboratoryOrderPermission]

    @extend_schema(
        request=LabOrderCreateSerializer,
        responses={201: LabOrderBatchResponseSerializer},
    )
    def post(self, request, consultation_id):
        serializer = LabOrderCreateSerializer(
            data=request.data,
            context={"request": request, "view": self},
        )
        serializer.is_valid(raise_exception=True)
        consultation = serializer.validated_data["consultation"]
        tests = serializer.validated_data["laboratory_tests"]
        priority = serializer.validated_data.get("priority", LabOrder.Priority.ROUTINE)
        clinical_instructions = serializer.validated_data.get("clinical_instructions", "")
        try:
            with transaction.atomic():
                locked_consultation = type(consultation).objects.select_for_update().get(
                    pk=consultation.pk,
                )
                orders = [
                    LabOrder(
                        consultation=locked_consultation,
                        lab_test=lab_test,
                        price=lab_test.price,
                        priority=priority,
                        clinical_instructions=clinical_instructions,
                        status=LabOrder.Status.PENDING,
                    )
                    for lab_test in tests
                ]
                LabOrder.objects.bulk_create(orders)
        except IntegrityError as error:
            raise ValidationError({
                "laboratory_tests": "A selected test was already ordered."
            }) from error

        orders = _lab_order_queryset_for(request.user).filter(
            consultation_id=consultation.pk,
            lab_test__in=tests,
        )
        return Response(
            {"orders": LabOrderSerializer(orders, many=True).data},
            status=status.HTTP_201_CREATED,
        )


class LabOrderListAPIView(generics.ListAPIView):
    queryset = LabOrder.objects.none()
    serializer_class = LabOrderSerializer
    permission_classes = [IsAuthenticated, LaboratoryOrderPermission]
    pagination_class = StandardPagination
    filter_backends = [DjangoFilterBackend, filters.SearchFilter, filters.OrderingFilter]
    filterset_class = LabOrderFilter
    search_fields = [
        "consultation__appointment__patient__user__first_name",
        "consultation__appointment__patient__user__last_name",
        "consultation__appointment__patient__user__email",
        "consultation__appointment__doctor__user__first_name",
        "consultation__appointment__doctor__user__last_name",
        "lab_test__name",
    ]
    ordering_fields = ["ordered_at", "status", "lab_test__price", "id"]
    ordering = ["-ordered_at", "id"]

    def get_queryset(self):
        return _lab_order_queryset_for(self.request.user)


class LabOrderDetailAPIView(generics.RetrieveAPIView):
    serializer_class = LabOrderSerializer
    permission_classes = [IsAuthenticated, LaboratoryOrderPermission]

    def get_queryset(self):
        return _lab_order_queryset_for(self.request.user)


class LabOrderStatusAPIView(APIView):
    permission_classes = [IsAuthenticated, LaboratoryOrderPermission]

    @extend_schema(
        request=LabOrderStatusSerializer,
        responses=LabOrderSerializer,
    )
    def patch(self, request, pk):
        with transaction.atomic():
            order = _lab_order_queryset_for(request.user).select_for_update(
                of=("self",)
            ).filter(pk=pk).first()
            if order is None:
                raise NotFound("Laboratory order not found.")
            serializer = LabOrderStatusSerializer(data=request.data, context={"order": order})
            serializer.is_valid(raise_exception=True)
            new_status = serializer.validated_data["status"]
            order.status = new_status
            if new_status == LabOrder.Status.COMPLETED:
                order.completed_at = timezone.now()
                order.completed_by = request.user
                order.save(update_fields=["status", "completed_at", "completed_by"])
                if order.report:
                    notify_lab_report_ready(lab_order=order)
            else:
                order.save(update_fields=["status"])
        return Response(LabOrderSerializer(order).data)


class LabOrderReportAPIView(APIView):
    permission_classes = [IsAuthenticated, LaboratoryReportPermission]
    parser_classes = [MultiPartParser, FormParser]

    def _get_order(self, request, pk):
        order = _lab_order_queryset_for(request.user).filter(pk=pk).first()
        if order is None:
            raise NotFound("Laboratory order not found.")
        return order

    @extend_schema(
        request=LabReportUploadSerializer,
        responses=LabOrderSerializer,
    )
    def post(self, request, pk):
        order = self._get_order(request, pk)
        serializer = LabReportUploadSerializer(
            data=request.data,
            context={"order": order},
        )
        serializer.is_valid(raise_exception=True)
        old_report = order.report.name if order.report else None
        order.report = serializer.validated_data["report"]
        order.report_uploaded_by = request.user
        order.report_uploaded_at = timezone.now()
        order.save(update_fields=["report", "report_uploaded_by", "report_uploaded_at"])
        if old_report and old_report != order.report.name:
            order.report.storage.delete(old_report)
        if order.status == LabOrder.Status.COMPLETED:
            notify_lab_report_ready(lab_order=order)
        return Response(LabOrderSerializer(order).data)

    @extend_schema(
        responses={
            (200, "application/pdf"): OpenApiResponse(
                response=OpenApiTypes.BINARY,
                description="Laboratory report PDF.",
            ),
        },
    )
    def get(self, request, pk):
        order = self._get_order(request, pk)
        if hasattr(request.user, "patient_profile") and order.status != LabOrder.Status.COMPLETED:
            raise NotFound("Laboratory report is not available.")
        if not order.report:
            raise NotFound("Laboratory report is not available.")
        try:
            report = order.report.open("rb")
        except (FileNotFoundError, ValueError):
            raise NotFound("Laboratory report is not available.")
        return FileResponse(
            report,
            as_attachment=True,
            filename=f"laboratory-report-{order.pk}.pdf",
            content_type="application/pdf",
        )
