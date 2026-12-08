from django.urls import path

from .views import (
    DoctorAccountCreateAPIView,
    DoctorListCreateAPIView,
    DoctorDetailAPIView,
    DoctorScheduleListCreateAPIView,
    DoctorScheduleDetailAPIView,
    DoctorLeaveListCreateAPIView,
    DoctorLeaveDetailAPIView,
    DoctorDashboardAPIView,
)


urlpatterns = [
    path(
        "doctor-accounts/",
        DoctorAccountCreateAPIView.as_view(),
        name="doctor-account-create",
    ),

    path(
        "dashboard/doctor/",
        DoctorDashboardAPIView.as_view(),
        name="doctor-dashboard"
    ),

    # Doctor profile APIs
    path(
        "doctors/",
        DoctorListCreateAPIView.as_view(),
        name="doctor-list-create"
    ),

    path(
        "doctors/<int:pk>/",
        DoctorDetailAPIView.as_view(),
        name="doctor-detail"
    ),

    # Doctor schedule APIs
    path(
        "doctor-schedules/",
        DoctorScheduleListCreateAPIView.as_view(),
        name="doctor-schedule-list-create"
    ),

    path(
        "doctor-schedules/<int:pk>/",
        DoctorScheduleDetailAPIView.as_view(),
        name="doctor-schedule-detail"
    ),

    # Doctor leave APIs
    path(
        "doctor-leaves/",
        DoctorLeaveListCreateAPIView.as_view(),
        name="doctor-leave-list-create"
    ),

    path(
        "doctor-leaves/<int:pk>/",
        DoctorLeaveDetailAPIView.as_view(),
        name="doctor-leave-detail"
    ),

]