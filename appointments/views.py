from django.shortcuts import get_object_or_404
from django.conf import settings
from django_filters.rest_framework import DjangoFilterBackend
from drf_spectacular.utils import extend_schema, OpenApiParameter
from rest_framework import filters, generics, status
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.response import Response
from rest_framework.views import APIView

from common.clinical_dev import (
    ClinicalDevModeMixin,
    get_local_development_receptionist,
)
from common.pagination import StandardPagination
from doctors.models import Doctor

from .filters import AppointmentFilter
from .models import Appointment
from .permissions import (
    CanCreateAppointment,
    CanListAppointments,
    IsActiveUser,
    has_any_role_permission,
    has_role_permission,
)
from .serializers import (
    AppointmentCreateSerializer,
    AppointmentDateQuerySerializer,
    AppointmentReadSerializer,
    AppointmentStatusSerializer,
    AvailableSlotsResponseSerializer,
    DailyQueueResponseSerializer,
    ReceptionistDashboardSerializer,
    RescheduleRequestSerializer,
)
from .services.availability import get_slot_availability
from .services.cancellation import cancel_appointment
from .services.common import validate_appointment_date
from .services.queue import get_daily_queue, get_receptionist_dashboard
from .services.rescheduling import reschedule_appointment
from .services.status import transition_appointment


class AppointmentDevModeMixin(ClinicalDevModeMixin):
    clinical_dev_requires_user = True

    @property
    def clinical_dev_mode(self):
        return (
            settings.DEBUG
            and self._local_development_request
            and (
                settings.APPOINTMENT_API_TEST_MODE
                or settings.RECEPTIONIST_API_TEST_MODE
            )
        )

    def get_development_user(self, request):
        if settings.RECEPTIONIST_API_TEST_MODE:
            return get_local_development_receptionist(request)
        return super().get_development_user(request)


def _appointments_visible_to(user):
    base = Appointment.objects.select_related(
        "patient__user",
        "doctor__user",
        "booked_by",
    )
    if user.is_superuser or has_role_permission(
        user,
        "appointments",
        "view_all",
    ):
        return base

    patient = getattr(user, "patient_profile", None)
    if patient is not None:
        return base.filter(patient=patient)

    doctor = getattr(user, "doctor_profile", None)
    if doctor is not None:
        if has_any_role_permission(
            user,
            ("appointments", "view_own"),
            ("appointments", "view"),
        ):
            return base.filter(doctor=doctor)
        return base.none()

    if has_role_permission(user, "appointments", "view"):
        return base
    return base.none()


class DoctorAvailableSlotsAPIView(AppointmentDevModeMixin, APIView):

    permission_classes = [IsActiveUser]
    serializer_class = AvailableSlotsResponseSerializer

    @extend_schema(
        parameters=[
            OpenApiParameter(
                name="date",
                type=str,
                location=OpenApiParameter.QUERY,
                required=True,
                description="Requested clinic date in YYYY-MM-DD format.",
            ),
        ],
        responses={200: AvailableSlotsResponseSerializer},
        description=(
            "Return active schedule slots that are not past or overlapping "
            "an active appointment."
        ),
    )
    def get(self, request, doctor_id):
        if "date" not in request.query_params:
            raise ValidationError({"date": "This query parameter is required."})
        date_serializer = AppointmentDateQuerySerializer(
            data={"date": request.query_params.get("date")}
        )
        date_serializer.is_valid(raise_exception=True)
        requested_date = date_serializer.validated_data["date"]
        validate_appointment_date(requested_date)

        doctor = get_object_or_404(
            Doctor.objects.filter(
                user__is_active=True,
                user__registration_status="approved",
                user__role__is_active=True,
            ).select_related("user", "user__role"),
            pk=doctor_id,
        )
        availability = get_slot_availability(doctor, requested_date)
        schedule = availability.schedule
        response_data = {
            "doctor_id": doctor.pk,
            "date": requested_date,
            "slot_duration_minutes": (
                schedule.slot_duration if schedule else None
            ),
            "total_slots": availability.total_slots,
            "available_slots_count": len(availability.available_slots),
            "available_slots": [
                {"start_time": start, "end_time": end}
                for start, end in availability.available_slots
            ],
        }
        return Response(response_data)


class AppointmentListCreateAPIView(
    AppointmentDevModeMixin,
    generics.ListCreateAPIView,
):

    serializer_class = AppointmentReadSerializer
    pagination_class = StandardPagination
    filter_backends = [
        DjangoFilterBackend,
        filters.SearchFilter,
        filters.OrderingFilter,
    ]
    filterset_class = AppointmentFilter
    search_fields = [
        "patient__user__first_name",
        "patient__user__last_name",
        "patient__user__phone",
    ]
    ordering_fields = ["date", "token_number", "start_time", "created_at"]
    ordering = ["date", "token_number"]

    def get_permissions(self):
        if self.request.method == "POST":
            return [CanCreateAppointment()]
        return [CanListAppointments()]

    def get_queryset(self):
        return _appointments_visible_to(self.request.user)

    def get_serializer_class(self):
        if self.request.method == "POST":
            return AppointmentCreateSerializer
        return AppointmentReadSerializer

    def create(self, request, *args, **kwargs):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        appointment = serializer.save()
        return Response(
            AppointmentReadSerializer(
                appointment,
                context=self.get_serializer_context(),
            ).data,
            status=status.HTTP_201_CREATED,
        )


class AppointmentDetailAPIView(
    AppointmentDevModeMixin,
    generics.RetrieveAPIView,
):

    serializer_class = AppointmentReadSerializer
    permission_classes = [CanListAppointments]

    def get_queryset(self):
        return _appointments_visible_to(self.request.user)


class AppointmentCancelAPIView(AppointmentDevModeMixin, APIView):

    permission_classes = [IsActiveUser]
    serializer_class = AppointmentReadSerializer

    @extend_schema(
        request=None,
        responses={200: AppointmentReadSerializer},
        description="Cancel an eligible booked appointment.",
    )
    def post(self, request, pk):
        appointment = cancel_appointment(
            appointment_id=pk,
            actor=request.user,
        )
        return Response(AppointmentReadSerializer(appointment).data)


class AppointmentRescheduleAPIView(AppointmentDevModeMixin, APIView):

    permission_classes = [IsActiveUser]
    serializer_class = RescheduleRequestSerializer

    @extend_schema(
        request=RescheduleRequestSerializer,
        responses={200: AppointmentReadSerializer},
        description="Move an eligible booked appointment to an available slot.",
    )
    def post(self, request, pk):
        serializer = RescheduleRequestSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        appointment = reschedule_appointment(
            appointment_id=pk,
            actor=request.user,
            **serializer.validated_data,
        )
        return Response(AppointmentReadSerializer(appointment).data)


class AppointmentStatusAPIView(AppointmentDevModeMixin, APIView):

    permission_classes = [IsActiveUser]
    serializer_class = AppointmentStatusSerializer

    @extend_schema(
        request=AppointmentStatusSerializer,
        responses={200: AppointmentReadSerializer},
        description="Apply a permitted appointment status transition.",
    )
    def patch(self, request, pk):
        serializer = AppointmentStatusSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        appointment = transition_appointment(
            appointment_id=pk,
            new_status=serializer.validated_data["status"],
            actor=request.user,
        )
        return Response(AppointmentReadSerializer(appointment).data)


class TodayAppointmentQueueAPIView(AppointmentDevModeMixin, APIView):

    permission_classes = [IsActiveUser]
    serializer_class = DailyQueueResponseSerializer

    @extend_schema(
        parameters=[
            OpenApiParameter(
                name="doctor",
                type=int,
                location=OpenApiParameter.QUERY,
                required=False,
            ),
            OpenApiParameter(
                name="status",
                type=str,
                location=OpenApiParameter.QUERY,
                required=False,
            ),
        ],
        responses={200: DailyQueueResponseSerializer},
        description="Return today's token-ordered appointment queue.",
    )
    def get(self, request):
        status_filter = request.query_params.get("status")
        if (
            status_filter is not None
            and status_filter not in Appointment.Status.values
        ):
            raise ValidationError({
                "status": "Select a valid appointment status."
            })

        user = request.user
        doctor = getattr(user, "doctor_profile", None)
        if doctor is not None:
            if not has_any_role_permission(
                user,
                ("appointments", "view_own_queue"),
                ("doctors", "view_dashboard"),
            ):
                raise PermissionDenied()
            requested_doctor = request.query_params.get("doctor")
            if requested_doctor and str(doctor.pk) != requested_doctor:
                raise PermissionDenied()
            doctor_id = doctor.pk
        else:
            if not has_any_role_permission(
                user,
                ("appointments", "view_queue"),
                ("appointments", "view_receptionist_dashboard"),
            ):
                raise PermissionDenied()
            doctor_id = request.query_params.get("doctor")
            if doctor_id is not None:
                try:
                    doctor_id = int(doctor_id)
                except ValueError as exc:
                    raise ValidationError({
                        "doctor": "Enter a valid doctor ID."
                    }) from exc

        return Response(
            get_daily_queue(
                doctor_id=doctor_id,
                status=status_filter,
            )
        )


class ReceptionistDashboardAPIView(AppointmentDevModeMixin, APIView):

    permission_classes = [IsActiveUser]
    serializer_class = ReceptionistDashboardSerializer

    @extend_schema(
        responses={200: ReceptionistDashboardSerializer},
        description=(
            "Return today's appointment statistics and doctor queues. Billing "
            "is explicitly marked unavailable until an Invoice model exists."
        ),
    )
    def get(self, request):
        if not has_role_permission(
            request.user,
            "appointments",
            "view_receptionist_dashboard",
        ):
            raise PermissionDenied()
        return Response(get_receptionist_dashboard())
