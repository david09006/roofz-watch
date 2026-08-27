# roofz-watch

Watches [roofz.eu](https://roofz.eu/huur/woningen?filter=location:Maastricht) for
Maastricht rental listings and alerts you on your Mac and phone the moment one appears.

Standard library only — no `pip install`, no virtualenv. Runs on macOS's built-in
`/usr/bin/python3`.

## Install

```bash
cd ~/roofz-watch && ./install.sh
```

This generates a private ntfy topic, installs a launchd agent that checks every 3
minutes, and prints your topic name.

Then, to get alerts on your phone:

1. Install the free **ntfy** app ([iOS](https://apps.apple.com/app/ntfy/id1625396347) /
   [Android](https://play.google.com/store/apps/details?id=io.heckel.ntfy))
2. Subscribe to the topic name the installer printed
3. Send yourself a test alert:

```bash
cd ~/roofz-watch && /usr/bin/python3 -m roofz_watch --test
```

**Keep the topic private.** ntfy has no accounts or passwords — the topic name *is* the
credential. Anyone who knows it receives your alerts.

## Usage

| Command | Effect |
|---|---|
| `python3 -m roofz_watch` | One check. This is what launchd runs. |
| `python3 -m roofz_watch --verbose` | Check and print what it found |
| `python3 -m roofz_watch --test` | Send a sample alert to both channels |
| `python3 -m roofz_watch --seed` | Re-record current listings without alerting |
| `./install.sh --uninstall` | Remove the agent (keeps config and state) |

## What triggers an alert

Every Maastricht rental listing, with no price or size filter:

- **New** — a listing id never seen before
- **Re-opened** — a listing returning to `available`, e.g. someone's application fell
  through

The first run records existing listings *silently*, so installing doesn't fire an alert
for every listing already on the site.

## How it works

The site is a Nuxt app, but its listing grid is fed by a JSON endpoint needing no
authentication, so there is no HTML scraping or browser automation involved:

```
https://roofz.eu/api/ms/listing/properties?...&filter[location]=Maastricht
```

| Module | Responsibility |
|---|---|
| `api.py` | Fetch and normalize listings |
| `store.py` | Read/write seen-state |
| `notify.py` | Deliver to macOS and ntfy |
| `cli.py` | Diff and orchestrate |

Two rules govern failure handling:

- **A failed read never advances state** — a network blip cannot cause a missed listing.
- **A failed notification never blocks the state write** — otherwise the same listing
  would alert on every subsequent run.

## Files

```
~/roofz-watch/                  code (this repo)
~/.roofz-watch/config.json      ntfy topic
~/.roofz-watch/seen.json        listing id -> last seen stage
~/.roofz-watch/log.txt          one line per run
~/Library/LaunchAgents/eu.roofz.watch.plist
```

State lives outside the repo so re-cloning can't wipe it and cause duplicate alerts.

## Checking it's alive

```bash
launchctl list | grep roofz && tail -5 ~/.roofz-watch/log.txt
```

The first column of `launchctl list` is the last exit status — it should be `0`.

## Tests

```bash
cd ~/roofz-watch && python3 -m unittest discover -s tests -t .
```

58 tests. No network, no notifications, no launchd — parsing is tested against a real
captured API response in `tests/fixtures/`.

## Limitations

- **No polling while the Mac is asleep.** launchd runs the missed check promptly on wake,
  so nothing is skipped, but an overnight listing reaches you when you open the lid. A
  cloud cron would be needed for true 24/7 coverage.
- **Notifies only.** It cannot apply for you, and it won't help if Roofz allocates by
  lottery or waitlist rather than first-come.
- Clickable Mac notifications need `brew install terminal-notifier`; without it the Mac
  banner has no link (the phone alert always does). No install is required either way.
