#!/bin/bash
#
# zram.sh — waybar module for zram0, doubles as the click handler.
#
#   (no argument)  emit waybar JSON describing the current state
#   toggle         flip zram on/off, notify, then emit JSON
#
# waybar runs this every 10s with no arguments for the status read, and once
# with "toggle" from the on-click handler. The privileged half of the work
# lives in /usr/local/sbin/zram-toggle.sh, reachable without a password prompt
# via the sudoers rule installed by zram-install.sh.
#
# sudo -n is used on purpose: if the sudoers rule is missing we want an instant
# clear failure rather than waybar blocking on a password prompt that will never
# be typed.

set -uo pipefail

readonly ZRAM_UNIT=dev-zram0.swap
readonly ZRAMCTL=/usr/local/sbin/zram-toggle.sh

# nf-md-memory and nf-fa-times, both present in JetBrainsMono Nerd Font.
readonly ICON_ON=$'\uf1b2'
readonly ICON_OFF=$'\uf00c'

is_on() { [[ $(systemctl is-active "$ZRAM_UNIT" 2>/dev/null) == active ]]; }

# Used and compressed bytes as whole MiB, from zramctl.
read_stats() {
	local raw compr
	raw=$(zramctl --bytes --output DATA,COMPR --noheadings 2>/dev/null)
	read -r raw compr <<<"$raw"
	printf '%s %s' \
		"$(( ${raw:-0} / 1048576 ))" \
		"$(( ${compr:-0} / 1048576 ))"
}

notify() {
	command -v notify-send >/dev/null 2>&1 || return 0
	notify-send -a zram -i "$1" "$2" "$3" 2>/dev/null
}

# Turn the last line of a helper error into something a notification can show.
explain() {
	local err=$1
	if [[ $err == *"password is required"* ]]; then
		echo "sudoers rule missing — run: sudo bash ~/.config/waybar/scripts/zram-install.sh"
	elif [[ -n ${err##*: } ]] && [[ $err == *"zram-toggle:"* ]]; then
		echo "${err##*zram-toggle: }"
	else
		echo "${err##*: }"
	fi
}

do_toggle() {
	local err verb
	if is_on; then
		verb=off
	else
		verb=on
	fi

	if err=$(sudo -n "$ZRAMCTL" "$verb" 2>&1); then
		if [[ $verb == on ]]; then
			notify "$ICON_ON" 'zram enabled' 'Compressed swap is active again.'
		else
			notify "$ICON_OFF" 'zram disabled' 'Nothing is being compressed.'
		fi
	else
		notify "$ICON_ON" "Could not turn zram $verb" "$(explain "$err")"
	fi
}

case "${1:-}" in
toggle) do_toggle ;;
esac

# ---- emit waybar JSON ----------------------------------------------------

if is_on; then
	read -r used compr <<<"$(read_stats)"
	if ((used > 0)); then
		pct=$(awk -v u="$used" -v c="$compr" \
			'BEGIN { printf (u > 0 ? c * 100.0 / u : 0) }')
		text=" ${ICON_ON} ${used}M"
		tip="zram ON — ${used} MiB swapped in, squeezed to ${compr} MiB (${pct}%)"
	else
		text=" ${ICON_ON} Idle"
		tip="zram ON — nothing compressed right now"
	fi
	tip="${tip}\nClick to disable compressed swap"
	state=on
else
	text=" ${ICON_OFF} Off"
	tip="zram OFF — compressed swap is inactive, so the kernel is not compressing anything"
	tip="${tip}\nClick to enable compressed swap"
	state=off
fi

printf '{"text":"%s","tooltip":"%s","class":"%s"}\n' "$text" "$tip" "$state"
