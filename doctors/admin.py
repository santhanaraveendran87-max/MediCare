from django.contrib import admin
from .models import Doctor
from .models import Doctor, DoctorSchedule

from .models import Doctor, DoctorSchedule, DoctorLeave

@admin.register(Doctor)
class DoctorAdmin(admin.ModelAdmin):

    list_display = (
        "id",
        "user",
        "specialization",
        "qualification",
        "experience_years",
        "consultation_fee",
        "is_available"
    )

    search_fields = (
        "user__first_name",
        "user__last_name",
        "user__email",
        "specialization"
    )

    list_filter = (
        "specialization",
        "is_available"
    )

    ordering = ("id",)


# Manage doctor schedules
@admin.register(DoctorSchedule)
class DoctorScheduleAdmin(admin.ModelAdmin):

    list_display = (
        "id",
        "doctor",
        "day_of_week",
        "start_time",
        "end_time",
        "slot_duration",
        "is_active"
    )

    list_filter = (
        "day_of_week",
        "is_active"
    )

    search_fields = (
        "doctor__user__first_name",
        "doctor__user__last_name",
        "doctor__specialization"
    )

    ordering = (
        "doctor",
        "day_of_week"
    )

# Manage doctor leave records
@admin.register(DoctorLeave)
class DoctorLeaveAdmin(admin.ModelAdmin):

    list_display = (
        "id",
        "doctor",
        "leave_date",
        "reason",
        "created_at"
    )

    list_filter = (
        "leave_date",
    )

    search_fields = (
        "doctor__user__first_name",
        "doctor__user__last_name",
        "reason"
    )

    ordering = (
        "leave_date",
    )

    readonly_fields = (
        "created_at",
    )