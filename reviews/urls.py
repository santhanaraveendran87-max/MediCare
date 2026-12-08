from django.urls import path

from .views import (
    AppointmentReviewAPIView,
    DoctorReviewListAPIView,
)


urlpatterns = [
    path(
        "appointments/<int:appointment_id>/review/",
        AppointmentReviewAPIView.as_view(),
        name="appointment-review",
    ),
    path(
        "doctors/<int:doctor_id>/reviews/",
        DoctorReviewListAPIView.as_view(),
        name="doctor-review-list",
    ),
]
