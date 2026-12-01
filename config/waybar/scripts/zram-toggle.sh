#!/bin/bash
#
# zram-toggle.sh — enable / disable the systemd-managed zram0 swap device.
#
# Installed to /usr/local/sbin/zram-toggle.sh, owned by root and not writable
# by anyone else. /etc/sudoers.d/zram-toggle grants the desktop user NOPASSWD
# access to exactly the "on" and "off" arguments and nothing more, so this
# script must not trust its environment and must not grow new subcommands.
#
#   zram-toggle.sh on      activate /dev/zram0
#   zram-toggle.sh off     deactivate /dev/zram0
#   zram-toggle.sh status  print "on" or "off"
#
# Turning zram off does not shrink the device or touch vm.swappiness, so the
# zram-generator config in /etc/systemd/zram-generator.conf is untouched and
# the next boot brings zram back exactly as it is now.
#
# Deliberately no `set -e`: every failure path below is checked explicitly, and
# `set -e` would abort on the harmless non-zero returns of the is_on/[[ ]] tests.

set -uo pipefail

readonly ZRAM_DEV=/dev/zram0
readonly ZRAM_UNIT=dev-zram0.swap

# swapoff has to migrate anything held in zram back into real RAM, so keep this
# much headroom free. Refuse rather than risk an OOM kill mid-migration.
readonly HEADROOM_BYTES=$((512 * 1024 * 1024))

note() { printf 'zram-toggle: %s\n' "$*" >&2; }
die() {
	note "$*"
	exit 1
}

# True when systemd currently has the swap unit active. Reading this needs no
# privileges, which is how the waybar script shows state without sudo.
is_on() { [[ $(systemctl is-active "$ZRAM_UNIT" 2>/dev/null) == active ]]; }

# Logical (uncompressed) bytes currently held in zram.
#
# mm_stat field 1 is orig_data_size and it is already in BYTES, despite what
# the zram sysfs documentation claims about 4 KiB pages. Verified against
# `zramctl --bytes`, which prints the mm_stat fields verbatim: with 1 page
# swapped in, mm_stat reads 4096 and zramctl reports DATA=4096 ("4K" in human
# units). Do not multiply by 4096 here.
zram_used_bytes() {
	local bytes
	bytes=$(awk 'NR==1 {print $1}' "/sys/block/zram0/mm_stat" 2>/dev/null)
	[[ $bytes =~ ^[0-9]+$ ]] || bytes=0
	printf '%s' "$bytes"
}

mem_available_bytes() {
	local kb
	kb=$(awk '/^MemAvailable:/ {print $2; exit}' /proc/meminfo)
	[[ $kb =~ ^[0-9]+$ ]] || kb=0
	printf '%s' "$((kb * 1024))"
}

# Adaptive so a barely-used zram reads "4 KiB" rather than a misleading "0 MiB".
human() {
	awk -v b="$1" 'BEGIN {
		if (b >= 1048576) printf "%.0f MiB", b / 1048576
		else printf "%.0f KiB", b / 1024
	}'
}

recent_error() {
	journalctl -u "$ZRAM_UNIT" -n 5 --no-pager 2>&1 |
		grep -v '^-- ' | tail -n 1
}

do_on() {
	if is_on; then
		note 'already on'
		return 0
	fi

	[[ -b $ZRAM_DEV ]] || die "$ZRAM_DEV does not exist"
	systemctl cat "$ZRAM_UNIT" >/dev/null 2>&1 ||
		die "$ZRAM_UNIT not found — is zram-generator installed?"

	note 'enabling...'
	systemctl start "$ZRAM_UNIT" 2>/dev/null ||
		die "systemctl start failed: $(recent_error)"

	sleep 0.2
	is_on || die 'systemctl reported success but the device is not in swapon'
	note 'on'
}

do_off() {
	if ! is_on; then
		note 'already off'
		return 0
	fi

	local used avail budget
	used=$(zram_used_bytes)
	avail=$(mem_available_bytes)
	budget=$((avail - HEADROOM_BYTES))

	if ((used > 0 && budget < used)); then
		die "refusing to disable: zram holds $(human "$used") but only $(human "$avail") of RAM is free (need $(human "$used") plus 512 MiB headroom). Free some memory first, or run 'swapoff $ZRAM_DEV' yourself if you accept the risk."
	fi

	if ((used > 0)); then
		note "migrating $(human "$used") out of zram into RAM..."
	fi

	note 'disabling...'
	systemctl stop "$ZRAM_UNIT" 2>/dev/null ||
		die "systemctl stop failed: $(recent_error)"

	if is_on; then
		die 'systemctl reported success but the device is still in swapon'
	fi
	note 'off'
}

case "${1:-}" in
on)
	((EUID == 0)) || die 'must run as root (try: sudo zram-toggle.sh on)'
	do_on
	;;
off)
	((EUID == 0)) || die 'must run as root (try: sudo zram-toggle.sh off)'
	do_off
	;;
status)
	is_on && echo on || echo off
	;;
*)
	printf 'usage: %s {on|off|status}\n' "${0##*/}" >&2
	exit 2
	;;
esac
