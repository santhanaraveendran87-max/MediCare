from datetime import timedelta

import django_filters
from django.utils import timezone
from rest_framework.exceptions import ValidationError

from .models import Doctor


class DoctorFilter(django_filters.FilterSet):
    consultation_fee_min = django_filters.NumberFilter(
        field_name="consultation_fee",
        lookup_expr="gte",
    )
    consultation_fee_max = django_filters.NumberFilter(
        field_name="consultation_fee",
        lookup_expr="lte",
    )
    minimum_rating = django_filters.NumberFilter(
        field_name="average_rating",
        lookup_expr="gte",
    )
    available_on = django_filters.DateFilter(
        method="filter_available_on",
    )

    class Meta:
        model = Doctor
        fields = [
            "specialization",
            "is_available",
            "experience_years",
            "department",
        ]

    def filter_available_on(self, queryset, name, value):
        today = timezone.localdate()
        if value < today:
            raise ValidationError({
                "available_on": "Availability date cannot be in the past."
            })
        if value > today + timedelta(days=30):
            raise ValidationError({
                "available_on": (
                    "Availability can only be checked up to 30 days ahead."
                )
            })
        return queryset.filter(
            is_available=True,
            user__is_active=True,
            schedules__is_active=True,
            schedules__day_of_week=value.weekday(),
        ).exclude(
            leaves__leave_date=value,
        ).distinct()
