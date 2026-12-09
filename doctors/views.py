from rest_framework import generics, filters
from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework import status
from rest_framework.exceptions import ValidationError
from rest_framework.permissions import AllowAny, IsAuthenticated

from django_filters.rest_framework import DjangoFilterBackend
from django.conf import settings
from django.db.models import Avg, Count
from django.utils import timezone

from common.clinical_dev import (
    ClinicalDevModeMixin,
    get_local_development_receptionist,
    is_local_development_request,
)
from common.pagination import StandardPagination
from accounts.permissions import HasRolePermission

from .models import (
    Doctor,
    DoctorSchedule,
    DoctorLeave
)

from .serializers import (
    DoctorAccountCreateSerializer,
    DoctorSerializer,
    DoctorScheduleSerializer,
    DoctorLeaveSerializer,
    DoctorDashboardSerializer,
)
from .services import get_doctor_dashboard
from .filters import DoctorFilter


class DoctorDevModeMixin(ClinicalDevModeMixin):

    @property
    def clinical_dev_mode(self):
        return (
            settings.DEBUG
            and self._local_development_request
            and (
                settings.CLINICAL_DEV_MODE
                or settings.DOCTOR_API_TEST_MODE
                or settings.RECEPTIONIST_API_TEST_MODE
            )
        )

    @property
    def clinical_dev_requires_user(self):
        return settings.RECEPTIONIST_API_TEST_MODE

    def get_development_user(self, request):
        if settings.RECEPTIONIST_API_TEST_MODE:
            return get_local_development_receptionist(request)
        return super().get_development_user(request)


def _role_has_permission(user, module, action):
    if not user or not user.is_authenticated:
        return False
    if user.is_superuser:
        return True
    role = getattr(user, "role", None)
    return bool(
        role
        and role.is_active
        and role.permissions.filter(
            module=module,
            action=action,
        ).exists()
    )


def _own_doctor(user):
    if not user or not user.is_authenticated:
        return None
    return getattr(user, "doctor_profile", None)


def _doctor_dev_bypass(request):
    return (
        request is not None
        and settings.DEBUG
        and settings.LOCAL_API_TEST_MODE_ENABLED
        and not settings.RECEPTIONIST_API_TEST_MODE
        and (
            settings.CLINICAL_DEV_MODE
            or settings.DOCTOR_API_TEST_MODE
        )
        and is_local_development_request(request)
    )


class DoctorAccountCreateAPIView(
    DoctorDevModeMixin,
    generics.CreateAPIView,
):
    serializer_class = DoctorAccountCreateSerializer
    required_permissions = {
        "POST": ("doctors", "create"),
    }

    def get_permissions(self):
        if _doctor_dev_bypass(self.request):
            return []
        return [IsAuthenticated(), HasRolePermission()]


# List and create doctor profiles
class DoctorListCreateAPIView(
    DoctorDevModeMixin,
    generics.ListCreateAPIView
):

    queryset = Doctor.objects.filter(
        user__is_active=True,
        user__registration_status="approved",
        user__role__is_active=True,
    ).select_related("user", "department").annotate(
        average_rating=Avg("appointments__review__rating"),
        review_count=Count("appointments__review", distinct=True),
    )

    serializer_class = DoctorSerializer

    pagination_class = StandardPagination

    filter_backends = [
        DjangoFilterBackend,
        filters.SearchFilter,
        filters.OrderingFilter
    ]

    filterset_class = DoctorFilter

    search_fields = [
        "user__first_name",
        "user__last_name",
        "user__email",
        "specialization",
        "qualification"
    ]

    ordering_fields = [
        "consultation_fee",
        "experience_years",
        "created_at",
        "user__first_name",
        "average_rating",
    ]

    ordering = ["id"]
    required_permissions = {
        "GET": ("doctors", "view"),
        "POST": ("doctors", "create"),
    }

    def get_permissions(self):
        if _doctor_dev_bypass(self.request):
            return []
        if self.request.method == "GET":
            return [AllowAny()]
        return [IsAuthenticated(), HasRolePermission()]

    def get_queryset(self):
        queryset = super().get_queryset()
        if _doctor_dev_bypass(self.request):
            return queryset
        if self.request.method == "GET":
            return queryset
        user = getattr(self.request, "user", None)
        if _role_has_permission(user, "doctors", "view_all"):
            return queryset
        doctor = _own_doctor(user)
        return queryset.filter(pk=doctor.pk) if doctor else queryset.none()


# Retrieve and update doctor profiles
class DoctorDetailAPIView(
    DoctorDevModeMixin,
    generics.RetrieveUpdateAPIView
):

    queryset = Doctor.objects.filter(
        user__is_active=True,
        user__registration_status="approved",
        user__role__is_active=True,
    ).select_related("user", "department").annotate(
        average_rating=Avg("appointments__review__rating"),
        review_count=Count("appointments__review", distinct=True),
    )

    serializer_class = DoctorSerializer
    required_permissions = {
        "GET": ("doctors", "view"),
        "PUT": ("doctors", "update"),
        "PATCH": ("doctors", "update"),
    }

    def get_permissions(self):
        if self.request.method == "GET":
            return [AllowAny()]
        return [IsAuthenticated(), HasRolePermission()]

    def get_queryset(self):
        queryset = super().get_queryset()
        if _doctor_dev_bypass(self.request):
            return queryset
        user = getattr(self.request, "user", None)
        if self.request.method == "GET":
            return queryset
        if (
            _role_has_permission(user, "doctors", "manage_all")
            or _role_has_permission(user, "doctors", "view_all")
        ):
            return queryset
        doctor = _own_doctor(user)
        return queryset.filter(pk=doctor.pk) if doctor else queryset.none()


class DoctorDashboardAPIView(
    DoctorDevModeMixin,
    APIView,
):
    clinical_dev_requires_user = True
    serializer_class = DoctorDashboardSerializer
    required_permissions = {
        "GET": ("doctors", "view_dashboard"),
    }

    def get_permissions(self):
        if _doctor_dev_bypass(self.request):
            return []
        return [IsAuthenticated(), HasRolePermission()]

    def get(self, request):
        doctor = _own_doctor(request.user)
        if doctor is None:
            return Response(
                {"detail": "An active doctor profile is required."},
                status=status.HTTP_403_FORBIDDEN,
            )

        serializer = DoctorDashboardSerializer(
            get_doctor_dashboard(doctor)
        )
        return Response(serializer.data)


# List and create doctor schedules
class DoctorScheduleListCreateAPIView(
    DoctorDevModeMixin,
    generics.ListCreateAPIView
):

    queryset = DoctorSchedule.objects.select_related(
        "doctor__user"
    ).all()

    serializer_class = DoctorScheduleSerializer

    pagination_class = StandardPagination

    filter_backends = [DjangoFilterBackend]

    filterset_fields = [
        "doctor",
        "day_of_week",
        "is_active"
    ]
    required_permissions = {
        "GET": ("doctors", "view_schedules"),
        "POST": ("doctors", "manage_schedules"),
    }

    def get_permissions(self):
        return [IsAuthenticated(), HasRolePermission()]

    def get_queryset(self):
        queryset = super().get_queryset()
        if _doctor_dev_bypass(self.request):
            return queryset
        user = getattr(self.request, "user", None)
        if (
            _role_has_permission(user, "doctors", "manage_all_schedules")
            or _role_has_permission(user, "doctors", "view_all_schedules")
        ):
            return queryset
        doctor = _own_doctor(user)
        return queryset.filter(doctor=doctor) if doctor else queryset.none()


# Retrieve, update and delete doctor schedules
class DoctorScheduleDetailAPIView(
    DoctorDevModeMixin,
    generics.RetrieveUpdateDestroyAPIView
):

    queryset = DoctorSchedule.objects.select_related(
        "doctor__user"
    ).all()

    serializer_class = DoctorScheduleSerializer
    required_permissions = {
        "GET": ("doctors", "view_schedules"),
        "PUT": ("doctors", "manage_schedules"),
        "PATCH": ("doctors", "manage_schedules"),
        "DELETE": ("doctors", "manage_schedules"),
    }

    def get_permissions(self):
        return [IsAuthenticated(), HasRolePermission()]

    def get_queryset(self):
        queryset = super().get_queryset()
        if _doctor_dev_bypass(self.request):
            return queryset
        user = getattr(self.request, "user", None)
        if (
            _role_has_permission(user, "doctors", "manage_all_schedules")
            or _role_has_permission(user, "doctors", "view_all_schedules")
        ):
            return queryset
        doctor = _own_doctor(user)
        return queryset.filter(doctor=doctor) if doctor else queryset.none()

    def perform_destroy(self, instance):
        if instance.doctor.appointments.filter(
            date__gte=timezone.localdate(),
            status__in=["Booked", "Checked-in", "In consultation"],
        ).exists():
            raise ValidationError("Existing future appointments conflict with schedule deletion.")
        instance.delete()


# List and create doctor leave records
class DoctorLeaveListCreateAPIView(
    DoctorDevModeMixin,
    generics.ListCreateAPIView
):

    queryset = DoctorLeave.objects.select_related(
        "doctor__user"
    ).all()

    serializer_class = DoctorLeaveSerializer

    pagination_class = StandardPagination

    filter_backends = [
        DjangoFilterBackend,
        filters.OrderingFilter
    ]

    filterset_fields = [
        "doctor",
        "leave_date"
    ]

    ordering_fields = [
        "leave_date",
        "created_at"
    ]

    ordering = ["leave_date"]
    required_permissions = {
        "GET": ("doctors", "view_leaves"),
        "POST": ("doctors", "manage_leaves"),
    }

    def get_permissions(self):
        return [IsAuthenticated(), HasRolePermission()]

    def get_queryset(self):
        queryset = super().get_queryset()
        if _doctor_dev_bypass(self.request):
            return queryset
        user = getattr(self.request, "user", None)
        if (
            _role_has_permission(user, "doctors", "manage_all_leaves")
            or _role_has_permission(user, "doctors", "view_all_leaves")
        ):
            return queryset
        doctor = _own_doctor(user)
        return queryset.filter(doctor=doctor) if doctor else queryset.none()


# Retrieve and delete doctor leave records
class DoctorLeaveDetailAPIView(
    DoctorDevModeMixin,
    generics.RetrieveDestroyAPIView
):

    queryset = DoctorLeave.objects.select_related(
        "doctor__user"
    ).all()

    serializer_class = DoctorLeaveSerializer
    required_permissions = {
        "GET": ("doctors", "view_leaves"),
        "DELETE": ("doctors", "manage_leaves"),
    }

    def get_permissions(self):
        return [IsAuthenticated(), HasRolePermission()]

    def get_queryset(self):
        queryset = super().get_queryset()
        if _doctor_dev_bypass(self.request):
            return queryset
        user = getattr(self.request, "user", None)
        if (
            _role_has_permission(user, "doctors", "manage_all_leaves")
            or _role_has_permission(user, "doctors", "view_all_leaves")
        ):
            return queryset
        doctor = _own_doctor(user)
        return queryset.filter(doctor=doctor) if doctor else queryset.none()
