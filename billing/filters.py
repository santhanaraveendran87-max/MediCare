import django_filters

from .models import Invoice, Payment


class InvoiceFilter(django_filters.FilterSet):
    status = django_filters.CharFilter(method="filter_status")
    date_from = django_filters.DateFilter(
        field_name="issued_at__date",
        lookup_expr="gte",
    )
    date_to = django_filters.DateFilter(
        field_name="issued_at__date",
        lookup_expr="lte",
    )
    payment_method = django_filters.CharFilter(
        field_name="payments__payment_method",
        lookup_expr="iexact",
    )

    class Meta:
        model = Invoice
        fields = ["patient", "appointment"]

    def filter_status(self, queryset, name, value):
        normalized = value.strip().lower()
        if normalized in {"unpaid", "pending"}:
            return queryset.filter(status=Invoice.Status.ISSUED)
        if normalized in Invoice.Status.values:
            return queryset.filter(status=normalized)
        return queryset.none()


class PaymentFilter(django_filters.FilterSet):
    patient = django_filters.NumberFilter(field_name="invoice__patient_id")
    date_from = django_filters.DateFilter(
        field_name="paid_at__date",
        lookup_expr="gte",
    )
    date_to = django_filters.DateFilter(
        field_name="paid_at__date",
        lookup_expr="lte",
    )

    class Meta:
        model = Payment
        fields = ["invoice", "payment_method"]
