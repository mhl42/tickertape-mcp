#!/usr/bin/env bash
# Run a command with an unlocked, throwaway GNOME Keyring, for testing the
# Secret Service on a Linux machine without a desktop session, such as CI.
# Do not use it on a desktop: it starts a second keyring daemon.
set -euo pipefail

bus="/run/user/$(id -u)/bus"
if [[ ! -S "${bus}" ]]; then
  dbus-daemon --session --fork --address="unix:path=${bus}"
fi
export DBUS_SESSION_BUS_ADDRESS="unix:path=${bus}"
XDG_DATA_HOME="$(mktemp -d)"
export XDG_DATA_HOME

printf 'test' | gnome-keyring-daemon --unlock --components=secrets --daemonize >/dev/null
"$@"
