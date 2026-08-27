"""Tests for fetching and normalizing listings.

Parsing is exercised against a real captured API response; fetching is
exercised with the HTTP layer stubbed. No test touches the network.
"""
from __future__ import annotations

import json
import unittest
from pathlib import Path
from unittest import mock

from roofz_watch import api

FIXTURE = Path(__file__).parent / "fixtures" / "maastricht-2026-08-14.json"


def load_fixture() -> dict:
    with open(FIXTURE, encoding="utf-8") as handle:
        return json.load(handle)


class NormalizeTest(unittest.TestCase):
    def setUp(self) -> None:
        self.raw = load_fixture()
        self.listings = api.normalize(self.raw["data"])

    def test_normalizes_every_listing_in_the_response(self) -> None:
        self.assertEqual(4, len(self.listings))

    def test_extracts_identity_fields(self) -> None:
        first = self.listings[0]

        self.assertEqual(12906689, first["id"])
        self.assertEqual("Duboisdomein 50 B19", first["title"])
        self.assertEqual("available", first["stage"])

    def test_builds_the_listing_url_from_the_slug(self) -> None:
        self.assertEqual(
            "https://roofz.eu/huur/woningen/duboisdomein-50-b19",
            self.listings[0]["url"],
        )

    def test_total_cost_sums_rent_and_service_costs(self) -> None:
        first = self.listings[0]

        self.assertEqual(498, first["rent"])
        self.assertEqual(253, first["service_costs"])
        self.assertEqual(751, first["total_cost"])

    def test_extracts_display_fields(self) -> None:
        first = self.listings[0]

        self.assertEqual("6229 EE", first["postal_code"])
        self.assertEqual("Maastricht", first["city"])
        self.assertEqual(19, first["living_area"])
        self.assertEqual("01 oktober 2026", first["available_at"])
        self.assertEqual(84, first["inquiries"])
        self.assertEqual("Beschikbaar", first["status_label"])

    def test_missing_price_fields_are_treated_as_zero(self) -> None:
        listings = api.normalize([{"id": 1, "slug": "x", "handover": {}}])

        self.assertEqual(0, listings[0]["total_cost"])

    def test_null_nested_objects_do_not_raise(self) -> None:
        """The API returns null for whole objects (e.g. `partner`), so a
        listing must survive any of them being absent."""
        listings = api.normalize(
            [{"id": 1, "slug": "x", "handover": None, "address": None,
              "characteristic": None, "statistics": None, "status": None}]
        )

        self.assertEqual(1, listings[0]["id"])
        self.assertEqual(0, listings[0]["total_cost"])

    def test_listing_without_an_id_is_skipped(self) -> None:
        self.assertEqual([], api.normalize([{"slug": "no-id"}]))


class FetchTest(unittest.TestCase):
    def test_returns_normalized_listings_from_a_single_page(self) -> None:
        raw = load_fixture()

        with mock.patch.object(api, "_get_json", return_value=raw) as fetcher:
            listings = api.fetch_listings()

        self.assertEqual(4, len(listings))
        self.assertEqual(1, fetcher.call_count)

    def test_requests_the_maastricht_rental_filter(self) -> None:
        raw = load_fixture()

        with mock.patch.object(api, "_get_json", return_value=raw) as fetcher:
            api.fetch_listings()

        url = fetcher.call_args[0][0]
        self.assertIn("filter%5Blocation%5D=Maastricht", url)
        self.assertIn("filter%5Bimport_type%5D=RentResident", url)
        self.assertIn("page=1", url)

    def test_follows_pagination_when_more_pages_exist(self) -> None:
        page_one = {"data": [{"id": 1, "slug": "a"}], "meta": {"last_page": 3}}
        page_two = {"data": [{"id": 2, "slug": "b"}], "meta": {"last_page": 3}}
        page_three = {"data": [{"id": 3, "slug": "c"}], "meta": {"last_page": 3}}

        with mock.patch.object(
            api, "_get_json", side_effect=[page_one, page_two, page_three]
        ) as fetcher:
            listings = api.fetch_listings()

        self.assertEqual([1, 2, 3], [item["id"] for item in listings])
        self.assertEqual(3, fetcher.call_count)

    def test_raises_fetch_error_when_the_transport_fails(self) -> None:
        with mock.patch.object(api, "_get_json", side_effect=OSError("no route")):
            with self.assertRaises(api.FetchError):
                api.fetch_listings()

    def test_raises_fetch_error_when_response_has_no_data_key(self) -> None:
        with mock.patch.object(api, "_get_json", return_value={"meta": {}}):
            with self.assertRaises(api.FetchError):
                api.fetch_listings()

    def test_raises_fetch_error_when_data_is_not_a_list(self) -> None:
        with mock.patch.object(api, "_get_json", return_value={"data": "nope"}):
            with self.assertRaises(api.FetchError):
                api.fetch_listings()

    def test_empty_result_set_is_valid_and_not_an_error(self) -> None:
        with mock.patch.object(
            api, "_get_json", return_value={"data": [], "meta": {"last_page": 1}}
        ):
            self.assertEqual([], api.fetch_listings())


if __name__ == "__main__":
    unittest.main()
