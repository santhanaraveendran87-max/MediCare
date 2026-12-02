from django.contrib import admin
from .models import DrugInfoCache


# Display cached drug information
@admin.register(DrugInfoCache)
class DrugInfoCacheAdmin(admin.ModelAdmin):

    list_display = (
        'id',
        'drug_name',
        'fetched_at'
    )

    search_fields = ('drug_name',)

    ordering = ('-fetched_at',)

    readonly_fields = (
        'drug_name',
        'data',
        'fetched_at'
    )

    def has_add_permission(self, request):
        return False