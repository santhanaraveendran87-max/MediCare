from rest_framework import generics, filters
from rest_framework.permissions import (
    IsAuthenticated,
    IsAdminUser
)

from django_filters.rest_framework import DjangoFilterBackend

from common.clinical_dev import ClinicalDevModeMixin
from common.pagination import StandardPagination

from .models import (
    Doctor,
    DoctorSchedule,
    DoctorLeave
)

from .serializers import (
    DoctorSerializer,
    DoctorScheduleSerializer,
    DoctorLeaveSerializer
)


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

    def get_permissions(self):

        if self.request.method == "POST":
            return [IsAuthenticated(), IsAdminUser()]

        return [IsAuthenticated()]


# Retrieve and update doctor profiles
class DoctorDetailAPIView(
    ClinicalDevModeMixin,
    generics.RetrieveUpdateAPIView
):

    queryset = Doctor.objects.select_related("user").all()

    serializer_class = DoctorSerializer

    def get_permissions(self):

        if self.request.method in ["PUT", "PATCH"]:
            return [IsAuthenticated(), IsAdminUser()]

        return [IsAuthenticated()]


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

    def get_permissions(self):

        if self.request.method == "POST":
            return [IsAuthenticated(), IsAdminUser()]

        return [IsAuthenticated()]


# Retrieve, update and delete doctor schedules
class DoctorScheduleDetailAPIView(
    ClinicalDevModeMixin,
    generics.RetrieveUpdateDestroyAPIView
):

    queryset = DoctorSchedule.objects.select_related(
        "doctor__user"
    ).all()

    serializer_class = DoctorScheduleSerializer

    def get_permissions(self):

        if self.request.method in ["PUT", "PATCH", "DELETE"]:
            return [IsAuthenticated(), IsAdminUser()]

        return [IsAuthenticated()]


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

    # Temporary permissions until team integration
    permission_classes = [
        IsAuthenticated,
        IsAdminUser
    ]


# Retrieve and delete doctor leave records
class DoctorLeaveDetailAPIView(
    ClinicalDevModeMixin,
    generics.RetrieveDestroyAPIView
):

    queryset = DoctorLeave.objects.select_related(
        "doctor__user"
    ).all()

    serializer_class = DoctorLeaveSerializer

    permission_classes = [
        IsAuthenticated,
        IsAdminUser
    ]