from django.urls import path
from rest_framework_simplejwt.views import TokenRefreshView

from .auth_serializers import (
    AdminLoginSerializer,
    DoctorSelfRegistrationSerializer,
    DoctorLoginSerializer,
    LabTechnicianLoginSerializer,
    PatientLoginSerializer,
    PharmacistLoginSerializer,
    ReceptionistLoginSerializer,
)
from .auth_views import (
    ChangePasswordView,
    LoginView,
    LogoutView,
    ProfileView,
    StaffSelfRegistrationView,
)
from patients.views import PatientRegisterAPIView


urlpatterns = [
    path("login/", LoginView.as_view(), name="auth-login"),
    path(
        "login/patient/",
        LoginView.as_view(serializer_class=PatientLoginSerializer),
        name="auth-login-patient",
    ),
    path(
        "login/doctor/",
        LoginView.as_view(serializer_class=DoctorLoginSerializer),
        name="auth-login-doctor",
    ),
    path(
        "login/receptionist/",
        LoginView.as_view(serializer_class=ReceptionistLoginSerializer),
        name="auth-login-receptionist",
    ),
    path(
        "login/lab-technician/",
        LoginView.as_view(serializer_class=LabTechnicianLoginSerializer),
        name="auth-login-lab-technician",
    ),
    path(
        "login/pharmacist/",
        LoginView.as_view(serializer_class=PharmacistLoginSerializer),
        name="auth-login-pharmacist",
    ),
    path(
        "login/admin/",
        LoginView.as_view(serializer_class=AdminLoginSerializer),
        name="auth-login-admin",
    ),
    path(
        "register/patient/",
        PatientRegisterAPIView.as_view(),
        name="auth-register-patient",
    ),
    path(
        "register/doctor/",
        StaffSelfRegistrationView.as_view(
            registration_role="Doctor",
            serializer_class=DoctorSelfRegistrationSerializer,
        ),
        name="auth-register-doctor",
    ),
    path(
        "register/receptionist/",
        StaffSelfRegistrationView.as_view(registration_role="Receptionist"),
        name="auth-register-receptionist",
    ),
    path(
        "register/lab-technician/",
        StaffSelfRegistrationView.as_view(registration_role="Lab Technician"),
        name="auth-register-lab-technician",
    ),
    path(
        "register/pharmacist/",
        StaffSelfRegistrationView.as_view(registration_role="Pharmacist"),
        name="auth-register-pharmacist",
    ),
    path("refresh/", TokenRefreshView.as_view(), name="auth-refresh"),
    path("logout/", LogoutView.as_view(), name="auth-logout"),
    path("profile/", ProfileView.as_view(), name="auth-profile"),
    path(
        "change-password/",
        ChangePasswordView.as_view(),
        name="auth-change-password",
    ),
]
