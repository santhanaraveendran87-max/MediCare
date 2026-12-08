from datetime import timedelta

import requests
from decouple import config
from django.utils import timezone

from prescriptions.models import DrugInfoCache


# External API configuration
OPENFDA_BASE_URL = config(
    "OPENFDA_BASE_URL",
    default="https://api.fda.gov/drug/label.json",
)

CACHE_DURATION = timedelta(hours=24)


# Custom exceptions
class DrugNotFoundError(Exception):
    pass


class DrugServiceUnavailableError(Exception):
    pass


class DrugBadRequestError(Exception):
    pass


# Retrieve drug information
def lookup_drug(drug_name):

    # Normalize the drug name
    drug_name = " ".join(drug_name.split()).lower()

    if not drug_name:
        raise DrugBadRequestError("Drug name is required")

    if len(drug_name) > 255:
        raise DrugBadRequestError("Drug name is too long")

    # Check for valid cached data
    cached_drug = DrugInfoCache.objects.filter(
        drug_name=drug_name,
        fetched_at__gt=timezone.now() - CACHE_DURATION
    ).first()

    if cached_drug:
        return cached_drug.data

    # Escape special characters in the search value
    search_name = drug_name.replace("\\", "\\\\")
    search_name = search_name.replace('"', '\\"')

    # Search using brand name or generic name
    params = {
        "search": (
            f'openfda.brand_name:"{search_name}" OR '
            f'openfda.generic_name:"{search_name}"'
        ),
        "limit": 1
    }

    # Call the external API
    try:
        response = requests.get(
            OPENFDA_BASE_URL,
            params=params,
            timeout=10
        )

        if response.status_code == 404:
            raise DrugNotFoundError(
                "Drug information not found"
            )
        if response.status_code == 400:
            raise DrugBadRequestError(
                "Invalid drug name or API query"
            )

        response.raise_for_status()

        result = response.json()

    except (requests.RequestException, ValueError) as exc:

        raise DrugServiceUnavailableError(
            "Drug information service is unavailable"
        ) from exc

    # Validate the API response
    if not isinstance(result, dict):
        raise DrugServiceUnavailableError(
            "Invalid response from drug information service"
        )

    results = result.get("results")

    if results == []:
        raise DrugNotFoundError(
            "Drug information not found"
        )

    if not isinstance(results, list) or not results:
        raise DrugServiceUnavailableError(
            "Invalid response from drug information service"
        )

    drug = results[0]

    if not isinstance(drug, dict):
        raise DrugServiceUnavailableError(
            "Invalid drug information"
        )

    openfda = drug.get("openfda") or {}

    if not isinstance(openfda, dict):
        raise DrugServiceUnavailableError(
            "Invalid drug information"
        )

    # Extract required drug information
    drug_data = {
        "drug_name": drug_name,
        "brand_name": openfda.get("brand_name", []),
        "generic_name": openfda.get("generic_name", []),
        "manufacturer": openfda.get(
            "manufacturer_name", []
        ),
        "purpose": drug.get("purpose", []),
        "indications": drug.get(
            "indications_and_usage", []
        ),
        "warnings": drug.get("warnings", []),
        "dosage": drug.get(
            "dosage_and_administration", []
        ),
        "contraindications": drug.get(
            "contraindications", []
        ),
        "adverse_reactions": drug.get(
            "adverse_reactions", []
        ),
        "source": "openFDA"
    }

    # Save or update PostgreSQL cache
    DrugInfoCache.objects.update_or_create(
        drug_name=drug_name,
        defaults={
            "data": drug_data
        }
    )

    return drug_data