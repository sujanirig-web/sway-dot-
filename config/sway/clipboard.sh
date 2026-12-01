#!/bin/sh
# Clipboard helpers for Sway — "the last copy/selection always wins".
#
#   * wl-clip-persist      keeps the clipboard alive after the source app closes
#   * clip-primary-to-copy mirrors a new primary selection into the clipboard
#   * clip-store           records every clipboard change into cliphist history
#
# Started via `exec_always` in the Sway config, so it also (re)starts on reload.
# Previous instances are stopped by PID (not by name) so this can never clobber
# unrelated processes.

RUNDIR="${XDG_RUNTIME_DIR:-/tmp}/anyroute-clip"
mkdir -p "$RUNDIR"

for f in "$RUNDIR"/*.pid; do
    [ -f "$f" ] || continue
    pid="$(cat "$f")"
    [ -n "$pid" ] && kill "$pid" 2>/dev/null
    rm -f "$f"
done
sleep 0.1

command -v wl-clip-persist >/dev/null 2>&1 && wl-clip-persist --clipboard regular </dev/null >/dev/null 2>&1 &
command -v wl-paste >/dev/null 2>&1 || exit 0
command -v cliphist >/dev/null 2>&1 || true

if command -v wl-clip-persist >/dev/null 2>&1; then
    echo $! > "$RUNDIR/persist.pid"
fi

[ -x "$HOME/.config/sway/clip-primary-to-copy.sh" ] && wl-paste --primary --watch "$HOME/.config/sway/clip-primary-to-copy.sh" &
echo $! > "$RUNDIR/primary.pid" 2>/dev/null

[ -x "$HOME/.config/sway/clip-store.sh" ] && wl-paste --watch "$HOME/.config/sway/clip-store.sh" &
echo $! > "$RUNDIR/store.pid" 2>/dev/null
