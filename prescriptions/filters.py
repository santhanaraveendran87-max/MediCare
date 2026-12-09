import django_filters

from .models import ClinicalPrescription


class ClinicalPrescriptionFilter(django_filters.FilterSet):
    patient = django_filters.NumberFilter(field_name="prescription__patient_id")
    doctor = django_filters.NumberFilter(field_name="prescription__doctor_id")
    date = django_filters.DateFilter(
        field_name="prescription__created_at",
        lookup_expr="date",
    )
    status = django_filters.CharFilter(method="filter_status")

    class Meta:
        model = ClinicalPrescription
        fields = ["patient", "doctor", "date", "status"]

    def filter_status(self, queryset, name, value):
        return queryset.filter(prescription__status=value.casefold())
