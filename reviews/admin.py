from django.contrib import admin

from .models import DoctorReview


@admin.register(DoctorReview)
class DoctorReviewAdmin(admin.ModelAdmin):

    list_display = ("id", "appointment", "rating", "created_at")
    list_filter = ("rating", "created_at")
    search_fields = (
        "appointment__doctor__user__first_name",
        "appointment__doctor__user__last_name",
        "appointment__patient__user__email",
    )
    ordering = ("-created_at",)
    readonly_fields = ("appointment", "rating", "comment", "created_at")

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False
