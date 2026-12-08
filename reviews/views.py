from django.shortcuts import get_object_or_404
from drf_spectacular.utils import extend_schema
from rest_framework import generics, status
from rest_framework.response import Response
from rest_framework.views import APIView

from appointments.permissions import IsActiveUser
from common.pagination import StandardPagination
from doctors.models import Doctor

from .models import DoctorReview
from .serializers import (
    DoctorReviewCreateSerializer,
    DoctorReviewReadSerializer,
)
from .services import create_doctor_review


class AppointmentReviewAPIView(APIView):

    permission_classes = [IsActiveUser]
    serializer_class = DoctorReviewCreateSerializer

    @extend_schema(
        request=DoctorReviewCreateSerializer,
        responses={201: DoctorReviewReadSerializer},
        description=(
            "Submit one review for the authenticated patient's completed "
            "appointment. Patient identity is never returned."
        ),
    )
    def post(self, request, appointment_id):
        serializer = DoctorReviewCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        review = create_doctor_review(
            appointment_id=appointment_id,
            actor=request.user,
            **serializer.validated_data,
        )
        return Response(
            DoctorReviewReadSerializer(review).data,
            status=status.HTTP_201_CREATED,
        )


class DoctorReviewListAPIView(generics.ListAPIView):

    permission_classes = [IsActiveUser]
    serializer_class = DoctorReviewReadSerializer
    pagination_class = StandardPagination
    queryset = DoctorReview.objects.none()

    def get_queryset(self):
        get_object_or_404(Doctor, pk=self.kwargs["doctor_id"])
        return DoctorReview.objects.filter(
            appointment__doctor_id=self.kwargs["doctor_id"],
        ).select_related(
            "appointment",
        )
