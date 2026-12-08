import logging
import re

import requests
from django.conf import settings
from django.core.cache import cache


logger = logging.getLogger(__name__)


class InvalidPincode(ValueError):
    pass


class PincodeNotFound(Exception):
    pass


class PincodeServiceUnavailable(Exception):
    pass


_PINCODE_PATTERN = re.compile(r"^[1-9][0-9]{5}$")
_POST_OFFICE_FIELDS = {
    "Name": "name",
    "BranchType": "branch_type",
    "DeliveryStatus": "delivery_status",
    "Division": "division",
    "District": "district",
    "Region": "region",
    "State": "state",
    "Country": "country",
    "Pincode": "pincode",
}


def lookup_pincode(pincode):
    if not _PINCODE_PATTERN.fullmatch(pincode):
        raise InvalidPincode("Enter a valid six-digit Indian pincode.")

    cache_key = f"patients:pincode:{pincode}"
    cached_result = cache.get(cache_key)
    if cached_result is not None:
        return cached_result

    timeout = settings.PINCODE_API_TIMEOUT
    cache_timeout = settings.PINCODE_CACHE_TIMEOUT
    if timeout <= 0 or cache_timeout <= 0:
        raise PincodeServiceUnavailable(
            "Pincode lookup is not configured correctly."
        )

    try:
        response = requests.get(
            f"{settings.PINCODE_API_BASE_URL.rstrip('/')}/{pincode}",
            timeout=timeout,
        )
        response.raise_for_status()
        payload = response.json()
    except (requests.RequestException, ValueError) as exc:
        logger.exception("India Post pincode lookup request failed.")
        raise PincodeServiceUnavailable(
            "Pincode lookup service is unavailable."
        ) from exc

    if not isinstance(payload, list) or not payload:
        logger.error("India Post pincode lookup returned an invalid response.")
        raise PincodeServiceUnavailable(
            "Pincode lookup service returned an invalid response."
        )
    result = payload[0]
    if not isinstance(result, dict):
        logger.error("India Post pincode lookup returned an invalid response.")
        raise PincodeServiceUnavailable(
            "Pincode lookup service returned an invalid response."
        )
    if result.get("Status") != "Success":
        if result.get("Status") == "Error":
            raise PincodeNotFound("No post offices were found for this pincode.")
        logger.error("India Post pincode lookup returned an unknown status.")
        raise PincodeServiceUnavailable(
            "Pincode lookup service returned an invalid response."
        )

    post_offices = result.get("PostOffice")
    if post_offices is None:
        raise PincodeNotFound("No post offices were found for this pincode.")
    if not isinstance(post_offices, list) or not post_offices:
        logger.error("India Post pincode lookup returned invalid post offices.")
        raise PincodeServiceUnavailable(
            "Pincode lookup service returned an invalid response."
        )
    if any(
        not isinstance(office, dict)
        or not office.get("Name")
        or not office.get("District")
        or not office.get("State")
        or str(office.get("Pincode", "")).strip() != pincode
        for office in post_offices
    ):
        logger.error("India Post pincode lookup returned invalid post offices.")
        raise PincodeServiceUnavailable(
            "Pincode lookup service returned an invalid response."
        )

    returned_pincodes = {
        str(office.get("Pincode", "")).strip()
        for office in post_offices
        if office.get("Pincode") is not None
    }
    if returned_pincodes and returned_pincodes != {pincode}:
        logger.error("India Post pincode lookup returned mismatched data.")
        raise PincodeServiceUnavailable(
            "Pincode lookup service returned mismatched location data."
        )

    districts = {
        str(office.get("District", "")).strip()
        for office in post_offices
        if office.get("District")
    }
    states = {
        str(office.get("State", "")).strip()
        for office in post_offices
        if office.get("State")
    }
    countries = {
        str(office.get("Country", "")).strip()
        for office in post_offices
        if office.get("Country")
    }
    cities = {
        str(office.get("City", "")).strip()
        for office in post_offices
        if office.get("City")
    }

    data = {
        "pincode": pincode,
        "city": next(iter(cities)) if len(cities) == 1 else None,
        "district": next(iter(districts)) if len(districts) == 1 else None,
        "state": next(iter(states)) if len(states) == 1 else None,
        "country": next(iter(countries)) if len(countries) == 1 else None,
        "post_offices": [
            {
                result_key: office.get(api_key)
                for api_key, result_key in _POST_OFFICE_FIELDS.items()
            }
            for office in post_offices
        ],
    }

    cache.set(cache_key, data, timeout=cache_timeout)
    return data
