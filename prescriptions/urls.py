from django.urls import path
from .views import DrugLookupAPIView
from .views_integration import (
    ClinicalPrescriptionCreateAPIView,
    ClinicalPrescriptionDetailAPIView,
    ClinicalPrescriptionListAPIView,
    DoctorMedicineListAPIView,
    PatientPrescriptionHistoryAPIView,
)


urlpatterns = [

    path(
        "medicines/catalogue/",
        DoctorMedicineListAPIView.as_view(),
        name="doctor-medicine-catalogue",
    ),
    path(
        "consultations/<int:consultation_id>/prescription/",
        ClinicalPrescriptionCreateAPIView.as_view(),
        name="clinical-prescription-create",
    ),
    path(
        "prescriptions/",
        ClinicalPrescriptionListAPIView.as_view(),
        name="clinical-prescription-list",
    ),
    path(
        "prescriptions/<int:pk>/",
        ClinicalPrescriptionDetailAPIView.as_view(),
        name="clinical-prescription-detail",
    ),
    path(
        "patients/<int:patient_id>/prescriptions/",
        PatientPrescriptionHistoryAPIView.as_view(),
        name="patient-prescription-history",
    ),

    path(
        "drugs/lookup/",
        DrugLookupAPIView.as_view(),
        name="drug-lookup"
    ),

]
