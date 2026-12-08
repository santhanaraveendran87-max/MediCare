import django_filters

from .models import PatientProfile


class PatientFilter(django_filters.FilterSet):

    blood_group = django_filters.ChoiceFilter(
        choices=PatientProfile.BloodGroup.choices
    )

    city = django_filters.CharFilter(
        field_name="city",
        lookup_expr="iexact"
    )

    class Meta:

        model = PatientProfile

        fields = [
            "blood_group",
            "city",
        ]