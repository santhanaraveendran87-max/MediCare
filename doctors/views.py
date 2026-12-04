from rest_framework import generics, filters
from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework import status
from rest_framework.permissions import (
    IsAuthenticated,
    IsAdminUser
)

from django_filters.rest_framework import DjangoFilterBackend
from django.conf import settings

from common.clinical_dev import ClinicalDevModeMixin
from common.pagination import StandardPagination
from accounts.permissions import HasRolePermission

from .models import (
    Doctor,
    DoctorSchedule,
    DoctorLeave
)

from .serializers import (
    DoctorSerializer,
    DoctorScheduleSerializer,
    DoctorLeaveSerializer,
    DoctorDashboardSerializer,
)
from .services import get_doctor_dashboard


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


def _clinical_dev_bypass():
    return settings.DEBUG and settings.CLINICAL_DEV_MODE


# List and create doctor profiles
class DoctorListCreateAPIView(
    ClinicalDevModeMixin,
    generics.ListCreateAPIView
):

    queryset = Doctor.objects.select_related("user").all()

    serializer_class = DoctorSerializer

    pagination_class = StandardPagination

    filter_backends = [
        DjangoFilterBackend,
        filters.SearchFilter,
        filters.OrderingFilter
    ]

    filterset_fields = [
        "specialization",
        "is_available",
        "experience_years"
    ]

    search_fields = [
        "user__first_name",
        "user__last_name",
        "specialization",
        "qualification"
    ]

    ordering_fields = [
        "consultation_fee",
        "experience_years",
        "created_at",
        "user__first_name"
    ]

    ordering = ["id"]
    required_permissions = {
        "GET": ("doctors", "view"),
        "POST": ("doctors", "create"),
    }

    def get_permissions(self):
        if _clinical_dev_bypass():
            return []
        return [IsAuthenticated(), HasRolePermission()]

    def get_queryset(self):
        queryset = super().get_queryset()
        if _clinical_dev_bypass():
            return queryset
        user = getattr(self.request, "user", None)
        if _role_has_permission(user, "doctors", "view_all"):
            return queryset
        doctor = _own_doctor(user)
        return queryset.filter(pk=doctor.pk) if doctor else queryset.none()


# Retrieve and update doctor profiles
class DoctorDetailAPIView(
    ClinicalDevModeMixin,
    generics.RetrieveUpdateAPIView
):

    queryset = Doctor.objects.select_related("user").all()

    serializer_class = DoctorSerializer
    required_permissions = {
        "GET": ("doctors", "view"),
        "PUT": ("doctors", "update"),
        "PATCH": ("doctors", "update"),
    }

    def get_permissions(self):
        return [IsAuthenticated(), HasRolePermission()]

    def get_queryset(self):
        queryset = super().get_queryset()
        if _clinical_dev_bypass():
            return queryset
        user = getattr(self.request, "user", None)
        if _role_has_permission(user, "doctors", "manage_all"):
            return queryset
        doctor = _own_doctor(user)
        return queryset.filter(pk=doctor.pk) if doctor else queryset.none()


class DoctorDashboardAPIView(
    ClinicalDevModeMixin,
    APIView,
):
    clinical_dev_requires_user = True
    serializer_class = DoctorDashboardSerializer
    required_permissions = {
        "GET": ("doctors", "view_dashboard"),
    }

    def get_permissions(self):
        if _clinical_dev_bypass():
            return []
        return [IsAuthenticated(), HasRolePermission()]

    def get(self, request):
        if _clinical_dev_bypass():
            doctor = _own_doctor(request.user)
        else:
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
    ClinicalDevModeMixin,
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
        if _clinical_dev_bypass():
            return queryset
        user = getattr(self.request, "user", None)
        if _role_has_permission(user, "doctors", "manage_all_schedules"):
            return queryset
        doctor = _own_doctor(user)
        return queryset.filter(doctor=doctor) if doctor else queryset.none()


# Retrieve, update and delete doctor schedules
class DoctorScheduleDetailAPIView(
    ClinicalDevModeMixin,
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
        if _clinical_dev_bypass():
            return queryset
        user = getattr(self.request, "user", None)
        if _role_has_permission(user, "doctors", "manage_all_schedules"):
            return queryset
        doctor = _own_doctor(user)
        return queryset.filter(doctor=doctor) if doctor else queryset.none()


# List and create doctor leave records
class DoctorLeaveListCreateAPIView(
    ClinicalDevModeMixin,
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
        if _clinical_dev_bypass():
            return queryset
        user = getattr(self.request, "user", None)
        if _role_has_permission(user, "doctors", "manage_all_leaves"):
            return queryset
        doctor = _own_doctor(user)
        return queryset.filter(doctor=doctor) if doctor else queryset.none()


# Retrieve and delete doctor leave records
class DoctorLeaveDetailAPIView(
    ClinicalDevModeMixin,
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
        if _clinical_dev_bypass():
            return queryset
        user = getattr(self.request, "user", None)
        if _role_has_permission(user, "doctors", "manage_all_leaves"):
            return queryset
        doctor = _own_doctor(user)
        return queryset.filter(doctor=doctor) if doctor else queryset.none()