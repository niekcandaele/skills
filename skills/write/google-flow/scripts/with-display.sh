#!/usr/bin/env bash
# Run a command with a display available.
#
# gflow drives some Flow features through a visible Chrome window and exits 28
# on a machine without a display. With a display this runs the command as is;
# without one it gives the command a throwaway Xvfb. xvfb-run is not used: it
# merges the command's stderr into stdout, which breaks `gflow --json`.
#
# Usage: with-display.sh gflow video i2v <media_name> "slow push in" --project <id> --json

set -euo pipefail

if (($# == 0)); then
	echo "usage: with-display.sh <command> [argument...]" >&2
	exit 2
fi

if [[ -n "${DISPLAY:-}" || -n "${WAYLAND_DISPLAY:-}" || "$(uname)" == "Darwin" ]]; then
	exec "$@"
fi

if ! command -v Xvfb >/dev/null 2>&1; then
	echo "with-display: this machine has no display and no Xvfb. Install Xvfb (Debian/Ubuntu: sudo apt-get install -y xvfb)." >&2
	exit 127
fi

work=$(mktemp -d)
child=''
xvfb_pid=''
stop() {
	# The command goes first, so that it never runs on without its display.
	kill "$child" 2>/dev/null && wait "$child" 2>/dev/null || true
	kill "$xvfb_pid" 2>/dev/null || true
	rm -rf "$work"
}
trap stop EXIT
trap 'exit 143' TERM INT HUP

# Only this user may open the display: Chrome on it holds the signed-in session.
# A cookie entry with no address and no display number matches whichever display Xvfb picks.
{
	printf '\xff\xff\x00\x00\x00\x00\x00\x12MIT-MAGIC-COOKIE-1\x00\x10'
	head -c 16 /dev/urandom
} >"$work/Xauthority"
# 1920x1080: Chrome opens at that size and nothing here can resize it.
Xvfb -displayfd 3 -auth "$work/Xauthority" -screen 0 1920x1080x24 -nolisten tcp 3>"$work/display" >"$work/xvfb.log" 2>&1 &
xvfb_pid=$!

for _ in $(seq 50); do
	[[ -s "$work/display" ]] && break
	kill -0 "$xvfb_pid" 2>/dev/null || break
	sleep 0.2
done
if [[ ! -s "$work/display" ]]; then
	echo "with-display: Xvfb did not start." >&2
	cat "$work/xvfb.log" >&2
	exit 1
fi

DISPLAY=":$(cat "$work/display")" XAUTHORITY="$work/Xauthority" "$@" <&0 &
child=$!
status=0
wait "$child" || status=$?
child=''
exit "$status"
