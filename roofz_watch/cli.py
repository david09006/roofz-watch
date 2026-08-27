"""Orchestration: fetch, diff against stored state, notify, persist."""
from __future__ import annotations

import argparse
import json
import os
import sys
from datetime import datetime
from pathlib import Path

from . import api, notify, store

AVAILABLE = "available"
DEFAULT_HOME = "~/.roofz-watch"
LOG_MAX_BYTES = 1_000_000
LOG_KEEP_LINES = 500


def diff(current: list, seen: dict) -> tuple:
    """Compare fetched listings against stored state.

    Returns `(alerts, new_state)` where alerts is a list of `(listing, reason)`
    with reason `"new"` or `"reopened"`. Pure: `seen` is not mutated.

    Listings previously seen but absent from `current` are carried into the new
    state unchanged, so a listing that disappears and comes back reads as
    `reopened` rather than `new`.
    """
    alerts = []
    state = dict(seen)

    for listing in current:
        listing_id = listing.get("id")
        if listing_id is None:
            continue

        key = str(listing_id)
        stage = listing.get("stage")
        previous = state.get(key)

        if previous is None:
            alerts.append((listing, "new"))
        elif previous != AVAILABLE and stage == AVAILABLE:
            alerts.append((listing, "reopened"))

        state[key] = stage

    return alerts, state


def home_dir() -> Path:
    """Runtime state lives outside the repo so a re-clone cannot wipe it."""
    return Path(os.environ.get("ROOFZ_WATCH_HOME") or os.path.expanduser(DEFAULT_HOME))


def log(home: Path, message: str) -> None:
    home.mkdir(parents=True, exist_ok=True)
    line = "{0} {1}\n".format(datetime.now().isoformat(timespec="seconds"), message)
    with open(home / "log.txt", "a", encoding="utf-8") as handle:
        handle.write(line)


def trim_log(home: Path) -> None:
    path = home / "log.txt"
    try:
        if path.stat().st_size <= LOG_MAX_BYTES:
            return
        lines = path.read_text(encoding="utf-8", errors="replace").splitlines(True)
        path.write_text("".join(lines[-LOG_KEEP_LINES:]), encoding="utf-8")
    except OSError:
        pass


def load_config(home: Path) -> dict:
    with open(home / "config.json", encoding="utf-8") as handle:
        config = json.load(handle)
    if not isinstance(config, dict):
        raise ValueError("config.json must contain a JSON object")
    return config


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="roofz-watch")
    parser.add_argument("--seed", action="store_true",
                        help="record current listings without notifying")
    parser.add_argument("--test", action="store_true",
                        help="send a sample alert through every channel")
    parser.add_argument("--verbose", action="store_true",
                        help="also print results to stdout")
    args = parser.parse_args(sys.argv[1:] if argv is None else argv)

    home = home_dir()
    trim_log(home)

    try:
        config = load_config(home)
    except (OSError, ValueError) as error:
        message = "config error ({0}/config.json): {1}".format(home, error)
        log(home, message)
        print(message, file=sys.stderr)
        return 1

    if args.test:
        notify.send(SAMPLE_LISTING, "new", config)
        log(home, "sent test alert")
        return 0

    seen_path = home / "seen.json"
    first_run = not seen_path.exists()

    try:
        listings = api.fetch_listings()
    except api.FetchError as error:
        # Deliberately leaves state untouched: advancing it here would mark a
        # listing seen without ever having alerted on it.
        log(home, "fetch failed, state unchanged: {0}".format(error))
        return 0

    seen = store.load(seen_path)
    alerts, state = diff(listings, seen)

    if first_run or args.seed:
        store.save(seen_path, state)
        log(home, "seeded {0} listings, no alerts sent".format(len(state)))
        if args.verbose:
            print("Seeded {0} listings.".format(len(state)))
        return 0

    for item, reason in alerts:
        try:
            notify.send(item, reason, config)
        except Exception as error:  # never block the state write
            log(home, "notify failed for {0}: {1}".format(item.get("id"), error))
        else:
            log(home, "{0}: {1} — {2}".format(reason, item.get("title"), item.get("url")))

    store.save(seen_path, state)
    log(home, "checked {0} listings, {1} alerts".format(len(listings), len(alerts)))

    if args.verbose:
        print("Checked {0} listings, {1} alerts.".format(len(listings), len(alerts)))
        for item, reason in alerts:
            print("  {0}: {1} — {2}".format(reason, item.get("title"), item.get("url")))

    return 0


SAMPLE_LISTING = {
    "id": 0,
    "title": "Test alert — Duboisdomein 50 B19",
    "url": "https://roofz.eu/huur/woningen?filter=location:Maastricht",
    "status_label": "Beschikbaar",
    "postal_code": "6229 EE",
    "city": "Maastricht",
    "rent": 498,
    "service_costs": 253,
    "total_cost": 751,
    "living_area": 19,
    "available_at": "01 oktober 2026",
    "inquiries": 84,
}
