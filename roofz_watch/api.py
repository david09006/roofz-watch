"""Client for the roofz.eu listing API.

The public site is a Nuxt app, but the listing grid is fed by this JSON
endpoint, which needs no authentication, cookies, or custom headers.
"""
from __future__ import annotations

import json
import urllib.error
import urllib.parse
import urllib.request

BASE_URL = "https://roofz.eu/api/ms/listing/properties"
LISTING_URL = "https://roofz.eu/huur/woningen/{slug}"
LOCATION = "Maastricht"
PER_PAGE = 100
MAX_PAGES = 20

USER_AGENT = "roofz-watch/1.0 (personal listing notifier)"


class FetchError(Exception):
    """Raised for any failure to obtain a usable response."""


def _build_url(page: int) -> str:
    params = [
        ("perPage", str(PER_PAGE)),
        ("page", str(page)),
        ("sort", "stage"),
        ("filter[stage]", "available"),
        ("filter[stage]", "option"),
        ("filter[location]", LOCATION),
        ("filter[import_type]", "RentResident"),
    ]
    return BASE_URL + "?" + urllib.parse.urlencode(params)


def _get_json(url: str, timeout: int) -> dict:
    """Perform one HTTP GET and parse the body as JSON."""
    request = urllib.request.Request(
        url, headers={"Accept": "application/json", "User-Agent": USER_AGENT}
    )
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return json.loads(response.read().decode("utf-8"))


def _int_or_zero(value) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return 0


def normalize(raw_listings: list) -> list:
    """Flatten API records into the shape the rest of the app uses.

    Every field is read defensively — the API returns null for entire nested
    objects — so one absent field can never stop a listing being reported.
    """
    listings = []

    for raw in raw_listings:
        if not isinstance(raw, dict) or raw.get("id") is None:
            continue

        handover = raw.get("handover") or {}
        address = raw.get("address") or {}
        characteristic = raw.get("characteristic") or {}
        statistics = raw.get("statistics") or {}
        status = raw.get("status") or {}

        rent = _int_or_zero(handover.get("price"))
        service_costs = _int_or_zero(handover.get("service_costs"))
        slug = raw.get("slug") or ""

        listings.append(
            {
                "id": raw.get("id"),
                "title": raw.get("title") or slug or str(raw.get("id")),
                "slug": slug,
                "url": LISTING_URL.format(slug=slug) if slug else "https://roofz.eu",
                "stage": raw.get("stage"),
                "status_label": status.get("label"),
                "street": address.get("street"),
                "postal_code": address.get("postal_code"),
                "city": address.get("location"),
                "rent": rent,
                "service_costs": service_costs,
                "total_cost": rent + service_costs,
                "living_area": characteristic.get("living_area"),
                "available_at": raw.get("available_at_label"),
                "inquiries": statistics.get("inquiries"),
            }
        )

    return listings


def fetch_listings(timeout: int = 20) -> list:
    """Return every current Maastricht rental listing.

    Raises FetchError on any transport, decoding, or shape problem so the
    caller can decline to advance state. An empty result set is a valid
    response, not an error.
    """
    raw_listings = []
    page = 1
    last_page = 1

    while page <= last_page and page <= MAX_PAGES:
        try:
            payload = _get_json(_build_url(page), timeout)
        except (OSError, urllib.error.URLError, ValueError) as error:
            raise FetchError("page {0}: {1}".format(page, error)) from error

        if not isinstance(payload, dict) or not isinstance(payload.get("data"), list):
            raise FetchError("page {0}: response had no usable 'data' list".format(page))

        raw_listings.extend(payload["data"])
        last_page = _int_or_zero((payload.get("meta") or {}).get("last_page")) or 1
        page += 1

    return normalize(raw_listings)
