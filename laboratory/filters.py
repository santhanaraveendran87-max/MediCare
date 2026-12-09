import django_filters

from .models import LabOrder


class LabOrderFilter(django_filters.FilterSet):
    patient = django_filters.NumberFilter(
        field_name="consultation__appointment__patient_id",
    )
    doctor = django_filters.NumberFilter(
        field_name="consultation__appointment__doctor_id",
    )
    laboratory_test = django_filters.NumberFilter(field_name="lab_test_id")
    status = django_filters.CharFilter(field_name="status")

    class Meta:
        model = LabOrder
        fields = ["patient", "doctor", "laboratory_test", "status"]
