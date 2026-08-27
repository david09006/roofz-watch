# Roofz Maastricht Listing Monitor — Design

**Date:** 2026-08-14
**Status:** Approved

## Problem

Rental listings for Maastricht on roofz.eu are claimed quickly — a listing sampled on
2026-08-13 already showed 84 inquiries. The user wants to learn about a new listing as
soon as it appears, on both their Mac and their phone, so they can apply early.

Out of scope: submitting applications. This tool notifies only.

## Data source

The site is a Nuxt app, but the listing grid is populated from a plain JSON endpoint that
requires no authentication, cookies, or custom headers:

```
https://roofz.eu/api/ms/listing/properties
  ?perPage=100
  &page=1
  &sort=stage
  &filter[stage]=available
  &filter[stage]=option
  &filter[location]=Maastricht
  &filter[import_type]=RentResident
```

`perPage=100` is used instead of the site's own `12` so a single request always covers the
full result set. If `meta.last_page > 1` the client fetches subsequent pages; with current
volume (4 listings) this never triggers, but the loop must exist so a surge is not
silently truncated.

Response shape: `{ "data": [...], "links": {...}, "meta": {...} }`.

### Fields consumed

| Field | Purpose |
|---|---|
| `id` (int) | Stable identity. The basis for "have I seen this?" |
| `title` | e.g. `Duboisdomein 50 B19` |
| `slug` | Builds the URL `https://roofz.eu/huur/woningen/<slug>` (verified 200) |
| `stage` | `available` / `option` / other. Drives re-open detection. |
| `status.label` | Human-readable Dutch status, e.g. `Beschikbaar` |
| `address.street`, `.house_number`, `.house_number_extension`, `.postal_code`, `.location` | Display |
| `handover.price` | Base rent (int, EUR/month) |
| `handover.service_costs` | Service costs (int, EUR/month) |
| `characteristic.living_area` | m² |
| `available_at_label` | e.g. `01 oktober 2026` |
| `statistics.inquiries` | Competition signal |

Total monthly cost is computed as `handover.price + handover.service_costs`, treating
missing values as 0. The top-level `price` object is empty on real records and is ignored.

All field access is defensive: a missing or null field renders as `?` rather than raising.
A listing must never fail to notify because one display field is absent.

## Architecture

A Python package at `~/roofz-watch/roofz_watch/`, run by launchd every 3 minutes.

**Standard library only.** No pip installs, no virtualenv. Runs on the system interpreter
`/usr/bin/python3` (3.9.6). This is a deliberate constraint: a background agent that
depends on an environment which can be upgraded out from under it will eventually fail
silently, which is the one failure mode that matters here.

### Modules

| Module | Responsibility | Depends on |
|---|---|---|
| `api.py` | Fetch and normalize listings. Speaks HTTP. | stdlib only |
| `store.py` | Load/save seen-state JSON. Pure data. | stdlib only |
| `notify.py` | Deliver one alert to macOS and ntfy. | stdlib only |
| `cli.py` | Orchestrate: fetch → diff → notify → persist. | all three |

Each of `api`, `store`, and `notify` is ignorant of the others. `cli` is the only module
that knows the whole story, which keeps the diff logic — the part with real edge cases —
testable without network, disk, or notification side effects.

### Public interfaces

```python
# api.py
def fetch_listings(timeout: int = 20) -> list[dict]
    """Return normalized listing dicts. Raises FetchError on any failure."""

class FetchError(Exception): ...

# store.py
def load(path: Path) -> dict[str, str]     # {"12906689": "available", ...}
def save(path: Path, state: dict) -> None  # atomic: write temp, then rename

# notify.py
def send(listing: dict, reason: str, config: dict) -> None
def send_test(config: dict) -> None

# cli.py
def diff(current: list[dict], seen: dict) -> tuple[list[tuple[dict, str]], dict]
    """Return (alerts, new_state). Pure function — no I/O."""
def main(argv: list[str]) -> int
```

`diff` being pure, and returning the next state rather than mutating, is what makes the
alerting rules testable in isolation.

The signatures above use builtin generics (`list[dict]`), which are not evaluatable at
runtime on Python 3.9. Every module therefore begins with `from __future__ import
annotations`. Without it the agent fails at import time on the system interpreter — a
failure that would only surface after installation.

### Data flow

```
launchd (every 180s)
   └─> cli.main()
         ├─> api.fetch_listings()          ── on FetchError: log, return 0, STATE UNTOUCHED
         ├─> store.load(SEEN_PATH)
         ├─> cli.diff(listings, seen)      ── pure
         ├─> notify.send(...) per alert    ── failures logged, do not abort the loop
         └─> store.save(SEEN_PATH, new_state)
```

## Files on disk

```
~/roofz-watch/                      # code + git repo
  roofz_watch/{__init__,api,store,notify,cli}.py
  tests/test_{api,store,diff}.py
  tests/fixtures/maastricht-2026-08-14.json
  install.sh                        # writes plist, loads agent
  README.md
~/.roofz-watch/                     # runtime state (not in git)
  config.json                       # {"ntfy_topic": "...", "poll_seconds": 180}
  seen.json                         # {"12906689": "available", ...}
  log.txt
~/Library/LaunchAgents/eu.roofz.watch.plist
```

Runtime state lives outside the repo so that `git clean` or a re-clone can never wipe the
seen-list and cause a burst of duplicate alerts.

## Alerting rules

Scope: every Maastricht listing. No price or size filtering.

An alert fires when:

1. **`new`** — the id is absent from `seen.json`.
2. **`reopened`** — the id is present, its stored stage is not `available`, and its current
   stage is `available`. This catches a listing whose prospective tenant fell through.

No alert fires for a listing whose stage is unchanged, or which moves *away* from
`available`. Every listing in the response, alerting or not, is written to the new state
with its current stage.

### Seeding

If `seen.json` does not exist, the run records all current listings **without notifying**,
logs `seeded N listings`, and exits. Without this, installation immediately fires an alert
for every existing listing and trains the user to ignore the notification.

`--seed` forces this behavior on demand.

### Disappearance

Listings absent from the response are retained in state, not deleted. A listing that
vanishes and returns should read as `reopened`, not `new`. Since state is keyed by integer
id and holds one short string per listing, unbounded growth is not a practical concern.

## Notification content

**Title:** `🏠 New: Duboisdomein 50 B19` (or `🔄 Re-opened: …`)

**Body:**
```
€751/mo (€498 + €253 service) · 19 m² · Beschikbaar
Duboisdomein 50 B19, 6229 EE Maastricht
From 01 oktober 2026 · 84 inquiries
```

**Link:** `https://roofz.eu/huur/woningen/duboisdomein-50-b19`

### Channels

Both are attempted for every alert; a failure in one is logged and does not prevent the
other. Notification failures never abort the run or prevent the state write — the listing
has been seen, and re-alerting on the next run would produce a notification loop.

**macOS.** Uses `terminal-notifier` when present on PATH (supports click-through to the
URL via `-open`), otherwise falls back to `osascript -e 'display notification'` with the
`Glass` sound. The fallback cannot carry a clickable link, so the URL is also written to
the log. No install step is required either way; `terminal-notifier` is a pure upgrade if
the user ever runs `brew install terminal-notifier`.

Both paths must escape the listing title before it reaches the shell — an apostrophe in a
street name breaks a naively built `osascript` string. `subprocess` is called with an
argument list, never `shell=True`.

**ntfy.** `POST https://ntfy.sh/<topic>` with headers `Title`, `Priority: high`, `Tags`,
and `Click: <listing url>` so the phone notification opens the listing on tap.

The topic name is the only access control ntfy provides — anyone who knows or guesses it
receives the alerts. The installer therefore generates a random topic of at least 20
characters from `secrets.token_urlsafe(16)`, rather than a guessable name like
`roofz-david`. This is documented in the README so the user understands why the topic
looks the way it does, and knows not to share it.

## Error handling

| Condition | Behavior |
|---|---|
| Network error, timeout, non-200 | Log, exit 0, **state untouched** |
| Response is not JSON, or lacks `data` | Log, exit 0, **state untouched** |
| `data` is an empty list | Treated as valid (may genuinely be zero listings). No alerts; state retains prior ids. |
| A single listing is malformed | Skip that listing, log it, process the rest |
| macOS notification fails | Log, continue |
| ntfy POST fails | Log, continue |
| `config.json` missing/invalid | Log a clear message naming the file, exit 1 |

The unifying rule: **a failed read never advances state, and a failed notification never
blocks it.** The first prevents missed listings; the second prevents notification loops.

Exit code is 0 for all recoverable conditions so launchd does not throttle the agent.
Logging appends to `log.txt` with an ISO timestamp per line. At the start of each run,
`cli` checks the log size and truncates it to the last 500 lines if it exceeds 1 MB, so
the file cannot grow without bound between manual cleanups.

## Scheduling

launchd user agent `eu.roofz.watch`, `StartInterval` 180, `RunAtLoad` true.

launchd fires a missed `StartInterval` job once, promptly, on wake — so closing the laptop
delays alerts but does not skip the catch-up check. This is the accepted limitation of a
local agent: no polling happens while the Mac is asleep. The user chose this over a cloud
cron, accepting the trade-off for setup simplicity and no third-party account.

`stdout`/`stderr` route to `~/.roofz-watch/log.txt` so launchd-level failures (e.g. a
syntax error preventing startup) are visible in the same place as application logs.

## CLI

| Invocation | Effect |
|---|---|
| `python3 -m roofz_watch` | One poll cycle. What launchd runs. |
| `… --seed` | Record current listings without notifying |
| `… --test` | Send a fake alert through both channels |
| `… --once --verbose` | Poll and print results to stdout, for debugging |
| `./install.sh` | Create `~/.roofz-watch`, generate ntfy topic, write and load the plist |
| `./install.sh --uninstall` | Unload and remove the agent; leaves state and config |

## Testing

`python3 -m unittest discover tests`. No network, no notifications, no launchd.

**`test_api.py`** — parses the captured fixture `maastricht-2026-08-14.json` (a real
response, 4 listings) into normalized dicts; verifies URL construction, total-cost
arithmetic (498 + 253 = 751), pagination handling when `meta.last_page > 1`, and that
non-200 / malformed-JSON responses raise `FetchError`. HTTP is stubbed.

**`test_store.py`** — round-trips state; a missing file loads as `{}`; a corrupt file loads
as `{}` with a log line rather than raising; `save` is atomic (temp file + rename), so an
interrupted write cannot leave truncated state.

**`test_diff.py`** — the core rules, as a pure function:
- unseen id → one `new` alert
- same listing on a second pass → no alert
- `option` → `available` → one `reopened` alert
- `available` → `option` → no alert
- a listing missing from the response is retained in the returned state
- an empty response produces no alerts and drops nothing

Explicitly tested at the `main` level: **a `FetchError` leaves `seen.json` byte-identical.**
This is the regression that would cause a missed listing, so it gets its own test rather
than relying on the error-handling table above.

## Verification before handoff

Beyond unit tests, the install is confirmed working by: running `--test` and seeing the
alert on both Mac and phone; running `--seed` and confirming `seen.json` holds the 4
current ids with no notifications fired; and confirming `launchctl list | grep roofz`
reports the agent loaded with last exit status 0.

## Deliberate omissions (YAGNI)

- No web UI or dashboard — the notification *is* the interface.
- No database — a flat JSON file for a few hundred integer keys is sufficient.
- No support for other cities or sites. The location is a single constant; generalizing
  before there is a second city is speculative.
- No auto-apply or form submission.
- No price/size filtering, per the user's explicit choice of full coverage.
