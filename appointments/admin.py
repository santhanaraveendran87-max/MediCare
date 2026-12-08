from django.contrib import admin
from .models import Appointment


@admin.register(Appointment)
class AppointmentAdmin(admin.ModelAdmin):

    list_display = (
        "id",
        "patient",
        "doctor",
        "date",
        "start_time",
        "end_time",
        "token_number",
        "status"
    )

    list_filter = (
        "status",
        "date",
        "doctor"
    )

    search_fields = (
        "patient__user__first_name",
        "patient__user__last_name",
        "patient__user__email",
        "doctor__user__first_name",
        "doctor__user__last_name"
    )

    readonly_fields = (
        "id",
        "patient",
        "doctor",
        "date",
        "start_time",
        "end_time",
        "token_number",
        "reason",
        "status",
        "booked_by",
        "created_at",
    )

    ordering = (
        "date",
        "token_number"
    )

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False