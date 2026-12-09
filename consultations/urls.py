from django.urls import path

from .views import ConsultationCompleteAPIView, ConsultationCreateAPIView, ConsultationDetailAPIView, PatientMedicalHistoryAPIView

urlpatterns = [
    path("appointments/<int:appointment_id>/consultation/", ConsultationCreateAPIView.as_view(), name="consultation-create"),
    path("consultations/<int:pk>/", ConsultationDetailAPIView.as_view(), name="consultation-detail"),
    path("consultations/<int:pk>/complete/", ConsultationCompleteAPIView.as_view(), name="consultation-complete"),
    path("patients/<int:patient_id>/medical-history/", PatientMedicalHistoryAPIView.as_view(), name="patient-medical-history"),
    path("patients/<int:patient_id>/history/", PatientMedicalHistoryAPIView.as_view(), name="patient-history"),
]
