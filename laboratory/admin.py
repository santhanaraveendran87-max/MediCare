from django.contrib import admin
from .models import LabTest


# Manage laboratory tests
@admin.register(LabTest)
class LabTestAdmin(admin.ModelAdmin):

    list_display = (
        "id",
        "name",
        "price",
        "description"
    )

    search_fields = ("name", "description")

    ordering = ("name",)