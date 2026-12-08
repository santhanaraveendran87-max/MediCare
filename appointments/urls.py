from django.urls import path

from .views import (
    AppointmentCancelAPIView,
    AppointmentDetailAPIView,
    AppointmentListCreateAPIView,
    AppointmentRescheduleAPIView,
    AppointmentStatusAPIView,
    DoctorAvailableSlotsAPIView,
    ReceptionistDashboardAPIView,
    TodayAppointmentQueueAPIView,
)


urlpatterns = [
    path(
        "doctors/<int:doctor_id>/slots/",
        DoctorAvailableSlotsAPIView.as_view(),
        name="doctor-available-slots",
    ),
    path(
        "appointments/",
        AppointmentListCreateAPIView.as_view(),
        name="appointment-list-create",
    ),
    path(
        "appointments/queue/today/",
        TodayAppointmentQueueAPIView.as_view(),
        name="appointment-queue-today",
    ),
    path(
        "queue/today/",
        TodayAppointmentQueueAPIView.as_view(),
        name="queue-today",
    ),
    path(
        "appointments/<int:pk>/",
        AppointmentDetailAPIView.as_view(),
        name="appointment-detail",
    ),
    path(
        "appointments/<int:pk>/cancel/",
        AppointmentCancelAPIView.as_view(),
        name="appointment-cancel",
    ),
    path(
        "appointments/<int:pk>/reschedule/",
        AppointmentRescheduleAPIView.as_view(),
        name="appointment-reschedule",
    ),
    path(
        "appointments/<int:pk>/status/",
        AppointmentStatusAPIView.as_view(),
        name="appointment-status",
    ),
    path(
        "dashboard/receptionist/",
        ReceptionistDashboardAPIView.as_view(),
        name="receptionist-dashboard",
    ),
]
