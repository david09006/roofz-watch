"""Alert delivery to macOS and to the user's phone via ntfy.

Every function here is best-effort. A notification failure is logged by the
caller but never raised: the listing has already been recorded as seen, so
raising would only produce a repeating alert on the next run.
"""
from __future__ import annotations

import shutil
import subprocess
import urllib.request

NTFY_URL = "https://ntfy.sh/{topic}"
REASON_PREFIX = {"new": "🏠 New", "reopened": "🔄 Re-opened"}


def _text(value, fallback: str = "?") -> str:
    return fallback if value in (None, "") else str(value)


def format_alert(listing: dict, reason: str) -> tuple:
    """Build the (title, body) pair shown on both channels."""
    prefix = REASON_PREFIX.get(reason, "🏠 Listing")
    title = "{0}: {1}".format(prefix, _text(listing.get("title"), "listing"))

    total = listing.get("total_cost") or 0
    rent = listing.get("rent") or 0
    service = listing.get("service_costs") or 0

    cost = "€{0}/mo (€{1} + €{2} service)".format(total, rent, service)
    area = "{0} m²".format(listing["living_area"]) if listing.get("living_area") else "? m²"

    address = "{0} {1}".format(
        _text(listing.get("postal_code"), ""), _text(listing.get("city"), "")
    ).strip()

    lines = [
        " · ".join([cost, area, _text(listing.get("status_label"), "")]).strip(" ·"),
        address,
        "From {0} · {1} inquiries".format(
            _text(listing.get("available_at")), _text(listing.get("inquiries"), "0")
        ),
    ]
    return title, "\n".join(line for line in lines if line)


def _applescript_quote(value: str) -> str:
    """Escape a value for inclusion in an AppleScript string literal."""
    return value.replace("\\", "\\\\").replace('"', '\\"')


def notify_mac(title: str, body: str, url: str) -> None:
    """Show a desktop notification, preferring a clickable one."""
    terminal_notifier = shutil.which("terminal-notifier")

    if terminal_notifier:
        command = [
            terminal_notifier,
            "-title", title,
            "-message", body,
            "-open", url,
            "-sound", "Glass",
        ]
    else:
        # osascript cannot carry a click-through URL, so the phone alert is the
        # one that links straight to the listing.
        script = 'display notification "{0}" with title "{1}" sound name "Glass"'.format(
            _applescript_quote(body.replace("\n", " · ")),
            _applescript_quote(title),
        )
        command = ["osascript", "-e", script]

    try:
        subprocess.run(command, check=False, capture_output=True, timeout=15)
    except (OSError, subprocess.SubprocessError):
        pass


def _post(request: urllib.request.Request, timeout: int = 15):
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return response.read()


def notify_ntfy(topic: str, title: str, body: str, url: str) -> None:
    """Push an alert to the phone, with the listing URL as a tap action."""
    if not topic:
        return

    request = urllib.request.Request(
        NTFY_URL.format(topic=topic),
        data=body.encode("utf-8"),
        headers={
            "Title": title,
            "Priority": "high",
            "Tags": "house",
            "Click": url,
        },
        method="POST",
    )

    try:
        _post(request)
    except (OSError, ValueError):
        pass


def send(listing: dict, reason: str, config: dict) -> None:
    """Deliver one alert to every channel.

    Channels are independent: a failure in one must not suppress the other.
    """
    title, body = format_alert(listing, reason)
    url = listing.get("url") or "https://roofz.eu"

    try:
        notify_mac(title, body, url)
    except Exception:
        pass

    try:
        notify_ntfy(config.get("ntfy_topic", ""), title, body, url)
    except Exception:
        pass
