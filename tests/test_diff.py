"""Tests for the alerting rules.

`diff` is pure, so these exercise the real decision logic with no network,
disk, or notification involvement.
"""
from __future__ import annotations

import unittest

from roofz_watch.cli import diff


def listing(listing_id: int, stage: str = "available") -> dict:
    return {"id": listing_id, "stage": stage, "title": f"Listing {listing_id}"}


class DiffTest(unittest.TestCase):
    def test_unseen_listing_produces_a_new_alert(self) -> None:
        alerts, _ = diff([listing(1)], seen={})

        self.assertEqual([(1, "new")], [(item["id"], reason) for item, reason in alerts])

    def test_listing_already_seen_produces_no_alert(self) -> None:
        alerts, _ = diff([listing(1)], seen={"1": "available"})

        self.assertEqual([], alerts)

    def test_listing_returning_to_available_produces_a_reopened_alert(self) -> None:
        alerts, _ = diff([listing(1, "available")], seen={"1": "option"})

        self.assertEqual(
            [(1, "reopened")], [(item["id"], reason) for item, reason in alerts]
        )

    def test_listing_leaving_available_produces_no_alert(self) -> None:
        alerts, _ = diff([listing(1, "option")], seen={"1": "available"})

        self.assertEqual([], alerts)

    def test_new_listing_that_is_not_available_still_alerts(self) -> None:
        """Worth knowing about even under option — it may free up shortly."""
        alerts, _ = diff([listing(1, "option")], seen={})

        self.assertEqual(
            [(1, "new")], [(item["id"], reason) for item, reason in alerts]
        )

    def test_state_records_the_current_stage_of_every_listing(self) -> None:
        _, state = diff([listing(1, "available"), listing(2, "option")], seen={})

        self.assertEqual({"1": "available", "2": "option"}, state)

    def test_listing_absent_from_response_is_retained_in_state(self) -> None:
        """Otherwise a listing that vanishes and returns reads as `new`."""
        _, state = diff([listing(1)], seen={"2": "occupied"})

        self.assertEqual({"1": "available", "2": "occupied"}, state)

    def test_empty_response_produces_no_alerts_and_drops_nothing(self) -> None:
        alerts, state = diff([], seen={"1": "available"})

        self.assertEqual([], alerts)
        self.assertEqual({"1": "available"}, state)

    def test_seen_state_is_not_mutated(self) -> None:
        seen = {"1": "option"}

        diff([listing(1, "available")], seen=seen)

        self.assertEqual({"1": "option"}, seen)

    def test_listing_without_an_id_is_skipped(self) -> None:
        alerts, state = diff([{"stage": "available"}, listing(2)], seen={})

        self.assertEqual(
            [(2, "new")], [(item["id"], reason) for item, reason in alerts]
        )
        self.assertEqual({"2": "available"}, state)


if __name__ == "__main__":
    unittest.main()
