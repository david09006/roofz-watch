#!/bin/bash
# Install (or remove) the roofz-watch launchd agent.
set -euo pipefail

LABEL="eu.roofz.watch"
REPO_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
HOME_DIR="${ROOFZ_WATCH_HOME:-$HOME/.roofz-watch}"
PLIST="$HOME/Library/LaunchAgents/$LABEL.plist"
PYTHON="/usr/bin/python3"
POLL_SECONDS=180

if [[ "${1:-}" == "--uninstall" ]]; then
  launchctl unload "$PLIST" 2>/dev/null || true
  rm -f "$PLIST"
  echo "Agent removed. Config and state kept in $HOME_DIR"
  exit 0
fi

mkdir -p "$HOME_DIR" "$HOME/Library/LaunchAgents"

# The ntfy topic is the only access control ntfy offers: anyone who knows the
# topic receives the alerts. So it is generated randomly rather than being
# something guessable like "roofz-david".
if [[ ! -f "$HOME_DIR/config.json" ]]; then
  TOPIC="roofz-$($PYTHON -c 'import secrets; print(secrets.token_urlsafe(16))')"
  cat > "$HOME_DIR/config.json" <<EOF
{
  "ntfy_topic": "$TOPIC",
  "poll_seconds": $POLL_SECONDS
}
EOF
  echo "Generated a private ntfy topic."
else
  TOPIC="$($PYTHON -c "import json;print(json.load(open('$HOME_DIR/config.json'))['ntfy_topic'])")"
  echo "Keeping existing config."
fi

cat > "$PLIST" <<EOF
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
    <key>Label</key>
    <string>$LABEL</string>
    <key>ProgramArguments</key>
    <array>
        <string>$PYTHON</string>
        <string>-m</string>
        <string>roofz_watch</string>
    </array>
    <key>WorkingDirectory</key>
    <string>$REPO_DIR</string>
    <key>EnvironmentVariables</key>
    <dict>
        <key>PYTHONPATH</key>
        <string>$REPO_DIR</string>
        <key>ROOFZ_WATCH_HOME</key>
        <string>$HOME_DIR</string>
    </dict>
    <key>StartInterval</key>
    <integer>$POLL_SECONDS</integer>
    <key>RunAtLoad</key>
    <true/>
    <key>StandardOutPath</key>
    <string>$HOME_DIR/log.txt</string>
    <key>StandardErrorPath</key>
    <string>$HOME_DIR/log.txt</string>
</dict>
</plist>
EOF

launchctl unload "$PLIST" 2>/dev/null || true
launchctl load "$PLIST"

echo
echo "Installed. Checking every ${POLL_SECONDS}s."
echo
echo "  Your ntfy topic:  $TOPIC"
echo
echo "Next: install the free ntfy app, subscribe to that topic, then run:"
echo "  cd $REPO_DIR && $PYTHON -m roofz_watch --test"
