"""Tests for alert delivery.

No test sends a real notification or makes a real request.
"""
from __future__ import annotations

import unittest
from unittest import mock

from roofz_watch import notify

LISTING = {
    "id": 12906689,
    "title": "Duboisdomein 50 B19",
    "url": "https://roofz.eu/huur/woningen/duboisdomein-50-b19",
    "status_label": "Beschikbaar",
    "street": "Duboisdomein",
    "postal_code": "6229 EE",
    "city": "Maastricht",
    "rent": 498,
    "service_costs": 253,
    "total_cost": 751,
    "living_area": 19,
    "available_at": "01 oktober 2026",
    "inquiries": 84,
}

CONFIG = {"ntfy_topic": "secret-topic"}


class FormatTest(unittest.TestCase):
    def test_new_listing_title_marks_it_as_new(self) -> None:
        title, _ = notify.format_alert(LISTING, "new")

        self.assertIn("New", title)
        self.assertIn("Duboisdomein 50 B19", title)

    def test_reopened_listing_title_marks_it_as_reopened(self) -> None:
        title, _ = notify.format_alert(LISTING, "reopened")

        self.assertIn("Re-opened", title)

    def test_body_shows_total_cost_with_its_breakdown(self) -> None:
        _, body = notify.format_alert(LISTING, "new")

        self.assertIn("751", body)
        self.assertIn("498", body)
        self.assertIn("253", body)

    def test_body_shows_address_area_availability_and_competition(self) -> None:
        _, body = notify.format_alert(LISTING, "new")

        self.assertIn("6229 EE", body)
        self.assertIn("19 m", body)
        self.assertIn("01 oktober 2026", body)
        self.assertIn("84", body)

    def test_missing_fields_render_without_raising(self) -> None:
        title, body = notify.format_alert({"id": 1, "title": "X"}, "new")

        self.assertIn("X", title)
        self.assertIsInstance(body, str)


class MacNotificationTest(unittest.TestCase):
    def test_uses_terminal_notifier_when_available(self) -> None:
        with mock.patch.object(notify.shutil, "which", return_value="/opt/tn"), \
                mock.patch.object(notify.subprocess, "run") as run:
            notify.notify_mac("Title", "Body", "https://example.com/x")

        command = run.call_args[0][0]
        self.assertEqual("/opt/tn", command[0])
        self.assertIn("-open", command)
        self.assertIn("https://example.com/x", command)

    def test_falls_back_to_osascript_when_terminal_notifier_is_absent(self) -> None:
        with mock.patch.object(notify.shutil, "which", return_value=None), \
                mock.patch.object(notify.subprocess, "run") as run:
            notify.notify_mac("Title", "Body", "https://example.com/x")

        command = run.call_args[0][0]
        self.assertEqual("osascript", command[0])

    def test_never_invokes_a_shell(self) -> None:
        """Listing titles come from the API. Passing them through a shell
        would let a street name containing quotes or backticks execute code."""
        with mock.patch.object(notify.shutil, "which", return_value=None), \
                mock.patch.object(notify.subprocess, "run") as run:
            notify.notify_mac("Title", "Body", "https://example.com/x")

        self.assertIsInstance(run.call_args[0][0], list)
        self.assertNotEqual(True, run.call_args[1].get("shell"))

    def test_escapes_quotes_before_embedding_in_applescript(self) -> None:
        """The AppleScript source is a string literal, so an unescaped double
        quote in a title would terminate it and break the notification."""
        with mock.patch.object(notify.shutil, "which", return_value=None), \
                mock.patch.object(notify.subprocess, "run") as run:
            notify.notify_mac('He said "hi"', "Body", "https://example.com/x")

        script = run.call_args[0][0][-1]
        self.assertIn('\\"hi\\"', script)

    def test_failure_is_swallowed(self) -> None:
        with mock.patch.object(notify.shutil, "which", return_value=None), \
                mock.patch.object(notify.subprocess, "run", side_effect=OSError):
            notify.notify_mac("Title", "Body", "https://example.com/x")


class NtfyTest(unittest.TestCase):
    def test_posts_to_the_configured_topic(self) -> None:
        with mock.patch.object(notify, "_post") as post:
            notify.notify_ntfy("secret-topic", "Title", "Body", "https://x/y")

        request = post.call_args[0][0]
        self.assertEqual("https://ntfy.sh/secret-topic", request.full_url)

    def test_sends_title_priority_and_click_through_link(self) -> None:
        with mock.patch.object(notify, "_post") as post:
            notify.notify_ntfy("secret-topic", "Title", "Body", "https://x/y")

        headers = {k.lower(): v for k, v in post.call_args[0][0].headers.items()}
        self.assertEqual("Title", headers["title"])
        self.assertEqual("high", headers["priority"])
        self.assertEqual("https://x/y", headers["click"])

    def test_body_is_sent_as_the_payload(self) -> None:
        with mock.patch.object(notify, "_post") as post:
            notify.notify_ntfy("secret-topic", "Title", "Body text", "https://x/y")

        self.assertEqual(b"Body text", post.call_args[0][0].data)

    def test_does_nothing_when_no_topic_is_configured(self) -> None:
        with mock.patch.object(notify, "_post") as post:
            notify.notify_ntfy("", "Title", "Body", "https://x/y")

        post.assert_not_called()

    def test_failure_is_swallowed(self) -> None:
        with mock.patch.object(notify, "_post", side_effect=OSError):
            notify.notify_ntfy("secret-topic", "Title", "Body", "https://x/y")


class SendTest(unittest.TestCase):
    def test_delivers_to_both_channels(self) -> None:
        with mock.patch.object(notify, "notify_mac") as mac, \
                mock.patch.object(notify, "notify_ntfy") as ntfy:
            notify.send(LISTING, "new", CONFIG)

        mac.assert_called_once()
        ntfy.assert_called_once()

    def test_phone_is_still_notified_when_the_mac_notification_fails(self) -> None:
        """The phone alert is the one that reaches the user when they are away,
        so a desktop failure must never suppress it."""
        with mock.patch.object(notify, "notify_mac", side_effect=OSError), \
                mock.patch.object(notify, "notify_ntfy") as ntfy:
            notify.send(LISTING, "new", CONFIG)

        ntfy.assert_called_once()


if __name__ == "__main__":
    unittest.main()
