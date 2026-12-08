from rest_framework import generics
from rest_framework.permissions import (
    IsAuthenticated,
    IsAdminUser
)
from accounts.permissions import HasRolePermission

from common.clinical_dev import ClinicalDevModeMixin
from common.pagination import StandardPagination

from .models import LabTest
from .serializers import LabTestSerializer


# List and create laboratory tests
class LabTestListCreateAPIView(
    ClinicalDevModeMixin,
    generics.ListCreateAPIView
):

    queryset = LabTest.objects.all()

    serializer_class = LabTestSerializer

    pagination_class = StandardPagination
    required_permissions = {
        "GET": ("laboratory", "view"),
        "POST": ("laboratory", "create"),
    }

    # Set permissions based on request method
    def get_permissions(self):
        return [IsAuthenticated(), HasRolePermission()]