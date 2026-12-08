from django.urls import path

from .views import (
    PatientRegisterAPIView,
    PatientCreateAPIView,
    PatientDetailAPIView,
    PincodeLookupAPIView,
)


urlpatterns = [

    path(
        "utils/pincode/<str:pincode>/",
        PincodeLookupAPIView.as_view(),
        name="pincode-lookup",
    ),

    # Public patient registration
    path(
        "auth/register/",
        PatientRegisterAPIView.as_view(),
        name="patient-register"
    ),

    # List and register patients
    path(
        "patients/",
        PatientCreateAPIView.as_view(),
        name="patient-create"
    ),

    # Retrieve and update patient
    path(
        "patients/<int:pk>/",
        PatientDetailAPIView.as_view(),
        name="patient-detail"
    ),

]