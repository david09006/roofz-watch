"""Tests for the run cycle: seed, alert, persist, and failure behavior."""
from __future__ import annotations

import io
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from roofz_watch import api, cli


def listing(listing_id: int, stage: str = "available") -> dict:
    return {
        "id": listing_id,
        "title": "Listing {0}".format(listing_id),
        "stage": stage,
        "url": "https://roofz.eu/huur/woningen/l{0}".format(listing_id),
    }


class CliTest(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.home = Path(self._tmp.name)
        self.seen_path = self.home / "seen.json"

        (self.home / "config.json").write_text(
            json.dumps({"ntfy_topic": "test-topic"}), encoding="utf-8"
        )

        patcher = mock.patch.dict(os.environ, {"ROOFZ_WATCH_HOME": str(self.home)})
        patcher.start()
        self.addCleanup(patcher.stop)

    def run_cli(self, argv=None, listings=None, error=None):
        target = mock.patch.object(
            api, "fetch_listings",
            side_effect=error if error else None,
            return_value=listings if listings is not None else [],
        )
        with target, mock.patch.object(cli.notify, "send") as send:
            code = cli.main(argv or [])
        return code, send

    def test_first_run_records_listings_without_notifying(self) -> None:
        """Installing must not fire an alert for every existing listing —
        that trains the user to ignore the notification."""
        code, send = self.run_cli(listings=[listing(1), listing(2)])

        self.assertEqual(0, code)
        send.assert_not_called()
        self.assertEqual({"1": "available", "2": "available"},
                         json.loads(self.seen_path.read_text()))

    def test_new_listing_after_seeding_is_notified(self) -> None:
        self.run_cli(listings=[listing(1)])

        _, send = self.run_cli(listings=[listing(1), listing(2)])

        self.assertEqual(1, send.call_count)
        self.assertEqual(2, send.call_args[0][0]["id"])
        self.assertEqual("new", send.call_args[0][1])

    def test_unchanged_listings_are_not_notified_again(self) -> None:
        self.run_cli(listings=[listing(1)])

        _, send = self.run_cli(listings=[listing(1)])

        send.assert_not_called()

    def test_fetch_failure_leaves_state_byte_identical(self) -> None:
        """The regression that would cause a missed listing: if a failed fetch
        advanced state, a listing seen only during the failure would be
        recorded as seen and never alerted on."""
        self.run_cli(listings=[listing(1)])
        before = self.seen_path.read_bytes()

        code, send = self.run_cli(error=api.FetchError("network down"))

        self.assertEqual(0, code)
        send.assert_not_called()
        self.assertEqual(before, self.seen_path.read_bytes())

    def test_fetch_failure_on_first_run_writes_no_state(self) -> None:
        self.run_cli(error=api.FetchError("network down"))

        self.assertFalse(self.seen_path.exists())

    def test_state_is_persisted_even_when_notification_fails(self) -> None:
        """Otherwise the listing alerts again on every subsequent run."""
        self.run_cli(listings=[listing(1)])

        with mock.patch.object(api, "fetch_listings",
                               return_value=[listing(1), listing(2)]), \
                mock.patch.object(cli.notify, "send", side_effect=OSError):
            code = cli.main([])

        self.assertEqual(0, code)
        self.assertIn("2", json.loads(self.seen_path.read_text()))

    def test_seed_flag_records_without_notifying_on_a_later_run(self) -> None:
        self.run_cli(listings=[listing(1)])

        _, send = self.run_cli(argv=["--seed"], listings=[listing(1), listing(2)])

        send.assert_not_called()
        self.assertIn("2", json.loads(self.seen_path.read_text()))

    def test_missing_config_is_a_clear_failure(self) -> None:
        (self.home / "config.json").unlink()
        stderr = io.StringIO()

        with mock.patch("sys.stderr", stderr):
            code, _ = self.run_cli(listings=[listing(1)])

        self.assertEqual(1, code)
        self.assertIn("config.json", stderr.getvalue())

    def test_run_is_logged(self) -> None:
        self.run_cli(listings=[listing(1)])

        self.assertIn("seeded", (self.home / "log.txt").read_text())

    def test_oversized_log_is_truncated(self) -> None:
        log_path = self.home / "log.txt"
        log_path.write_text("x" * 40 + "\n" * 2000, encoding="utf-8")

        with mock.patch.object(cli, "LOG_MAX_BYTES", 100):
            self.run_cli(listings=[listing(1)])

        self.assertLess(len(log_path.read_text().splitlines()), 600)


if __name__ == "__main__":
    unittest.main()
