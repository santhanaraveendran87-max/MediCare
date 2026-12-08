from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from accounts.permissions import HasRolePermission

from common.clinical_dev import ClinicalDevModeMixin

from .serializers import DrugLookupSerializer

from .services.openfda_service import (
    lookup_drug,
    DrugBadRequestError,
    DrugNotFoundError,
    DrugServiceUnavailableError,
)


# Retrieve drug information
class DrugLookupAPIView(ClinicalDevModeMixin, APIView):

    permission_classes = [IsAuthenticated]
    serializer_class = DrugLookupSerializer
    required_permissions = {
        "GET": ("prescriptions", "view"),
    }
    def get_permissions(self):
        return [IsAuthenticated(), HasRolePermission()]

    def get(self, request):

        # Validate query parameters
        serializer = DrugLookupSerializer(
            data=request.query_params
        )

        if not serializer.is_valid():
            return Response(
                {
                    "error": "Invalid drug name",
                    "details": serializer.errors
                },
                status=status.HTTP_400_BAD_REQUEST
            )

        drug_name = serializer.validated_data["name"]

        try:

            # Retrieve cached or external drug data
            data = lookup_drug(drug_name)

            return Response(
                data,
                status=status.HTTP_200_OK
            )

        except DrugNotFoundError as exc:

            return Response(
                {
                    "error": str(exc),
                    "details": {}
                },
                status=status.HTTP_404_NOT_FOUND
            )

        except DrugBadRequestError as exc:

            return Response(
                {
                    "error": str(exc),
                    "details": {}
                },
                status=status.HTTP_400_BAD_REQUEST
            )

        except DrugServiceUnavailableError as exc:

            return Response(
                {
                    "error": str(exc),
                    "details": {}
                },
                status=status.HTTP_503_SERVICE_UNAVAILABLE
            )

        except ValueError as exc:

            return Response(
                {
                    "error": str(exc),
                    "details": {}
                },
                status=status.HTTP_400_BAD_REQUEST
            )
