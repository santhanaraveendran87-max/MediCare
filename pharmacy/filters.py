import django_filters
from django.db.models import F

from .models import Medicine


class MedicineFilter(django_filters.FilterSet):
    low_stock = django_filters.BooleanFilter(method="filter_low_stock")
    expiry_before = django_filters.DateFilter(
        field_name="expiry_date",
        lookup_expr="lte",
    )

    class Meta:
        model = Medicine
        fields = ["manufacturer"]

    def filter_low_stock(self, queryset, name, value):
        if value is None:
            return queryset
        if value:
            return queryset.filter(stock_quantity__lte=F("low_stock_threshold"))
        return queryset.filter(stock_quantity__gt=F("low_stock_threshold"))
