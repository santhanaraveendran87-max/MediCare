from rest_framework import status, generics, filters
from django.conf import settings
from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework.permissions import (
    AllowAny,
    IsAuthenticated
)

from django_filters.rest_framework import DjangoFilterBackend

from .models import PatientProfile

from .serializers import (
    PatientRegistrationSerializer,
    PatientManagementSerializer
)

from .permissions import (
    CanRegisterPatient,
    CanViewPatient,
    CanUpdatePatient
)

from .filters import PatientFilter
from common.pagination import PatientPagination


# Check whether temporary local testing is enabled
def is_patient_test_mode():

    return (
        settings.DEBUG
        and getattr(settings, "PATIENT_API_TEST_MODE", False)
    )


# Task 1: Public patient self-registration
class PatientRegisterAPIView(APIView):

    permission_classes = [AllowAny]

    authentication_classes = []

    serializer_class = PatientRegistrationSerializer

    def post(self, request):

        serializer = PatientRegistrationSerializer(
            data=request.data
        )

        serializer.is_valid(raise_exception=True)

        serializer.save()

        return Response(
            {
                "message": "Patient registered successfully.",
                "patient": serializer.data
            },
            status=status.HTTP_201_CREATED
        )


# Task 1 and Task 2: List and register patients
class PatientCreateAPIView(generics.ListCreateAPIView):

    # Retrieve patients with related User and Role
    queryset = PatientProfile.objects.select_related(
        "user",
        "user__role"
    ).all().order_by("id")

    # Shared pagination
    pagination_class = PatientPagination

    # Filtering, searching and ordering
    filter_backends = [
        DjangoFilterBackend,
        filters.SearchFilter,
        filters.OrderingFilter
    ]

    filterset_class = PatientFilter

    # Search fields
    search_fields = [
        "user__first_name",
        "user__last_name",
        "user__phone",
        "user__email"
    ]

    # Ordering fields
    ordering_fields = [
        "id",
        "user__first_name",
        "user__date_joined"
    ]

    ordering = ["id"]

    # Temporary local testing without authentication
    def get_authenticators(self):

        if is_patient_test_mode():

            return []

        return super().get_authenticators()

    # Select permission according to request method
    def get_permissions(self):

        # Temporary local development testing
        if is_patient_test_mode():

            return [AllowAny()]

        # Staff patient registration
        if self.request.method == "POST":

            return [
                IsAuthenticated(),
                CanRegisterPatient()
            ]

        # List patients
        return [
            IsAuthenticated(),
            CanViewPatient()
        ]

    # Select serializer according to request method
    def get_serializer_class(self):

        if self.request.method == "POST":

            return PatientRegistrationSerializer

        return PatientManagementSerializer

    # Register patient
    def create(self, request, *args, **kwargs):

        serializer = self.get_serializer(
            data=request.data
        )

        serializer.is_valid(raise_exception=True)

        serializer.save()

        return Response(
            {
                "message": "Patient registered successfully.",
                "patient": serializer.data
            },
            status=status.HTTP_201_CREATED
        )


# Task 2: Retrieve and update patient
class PatientDetailAPIView(
    generics.RetrieveUpdateAPIView
):

    # Retrieve patient with related User and Role
    queryset = PatientProfile.objects.select_related(
        "user",
        "user__role"
    ).all()

    serializer_class = PatientManagementSerializer

    # Disable list filters for individual patient
    filter_backends = []

    # Temporary local testing without authentication
    def get_authenticators(self):

        if is_patient_test_mode():

            return []

        return super().get_authenticators()

    # Select permission according to request method
    def get_permissions(self):

        # Temporary local development testing
        if is_patient_test_mode():

            return [AllowAny()]

        # Update patient
        if self.request.method in ["PUT", "PATCH"]:

            return [
                IsAuthenticated(),
                CanUpdatePatient()
            ]

        # Retrieve patient
        return [
            IsAuthenticated(),
            CanViewPatient()
        ]

    # Update patient information
    def update(self, request, *args, **kwargs):

        # Identify full or partial update
        partial = kwargs.pop("partial", False)

        # Retrieve patient
        patient = self.get_object()

        # Validate updated details
        serializer = self.get_serializer(
            patient,
            data=request.data,
            partial=partial
        )

        serializer.is_valid(raise_exception=True)

        # Save updated details
        serializer.save()

        return Response(
            {
                "message": "Patient updated successfully.",
                "patient": serializer.data
            },
            status=status.HTTP_200_OK
        )