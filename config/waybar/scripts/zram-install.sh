#!/bin/bash
#
# zram-install.sh — one-time installer for the waybar zram toggle.
#
# Run once with sudo:
#     sudo bash ~/.config/waybar/scripts/zram-install.sh
#
# It installs the root-owned helper to /usr/local/sbin and writes a sudoers
# rule that lets your user run ONLY "zram-toggle.sh on" and "zram-toggle.sh off"
# without a password. The installed copy is owned by root and mode 0755, so it
# is not user-writable — that is what keeps this from being a root hole. The
# editable source in this directory only takes effect if you re-run this
# installer, which needs your password.
#
# Safe to re-run: it overwrites both files and verifies the result.

set -euo pipefail

readonly SRC="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/zram-toggle.sh"
readonly DST=/usr/local/sbin/zram-toggle.sh
readonly SUDOERS=/etc/sudoers.d/zram-toggle
readonly RULE_USER="${SUDO_USER:-$(id -un)}"

[[ $EUID -eq 0 ]] || {
	echo "run me with sudo: sudo bash $0" >&2
	exit 1
}

[[ -r $SRC ]] || {
	echo "cannot read $SRC" >&2
	exit 1
}

echo "==> validating $SRC"
bash -n "$SRC"

# The sudoers rule is generated from the real user name so this works for any
# account, but the command list is deliberately just the two mutating verbs.
# "status" is intentionally absent: reading systemd state needs no privileges.
echo "==> installing $DST"
install -o root -g root -m 0755 "$SRC" "$DST"

echo "==> writing $SUDOERS"
tmp=$(mktemp)
trap 'rm -f "$tmp"' EXIT
cat >"$tmp" <<-EOF
	# Managed by zram-install.sh — desktop zram toggle button.
	# Grants passwordless access to exactly two verbs of a root-owned script.
	$RULE_USER ALL=(root) NOPASSWD: $DST on, $DST off
	# Defaults from the main sudoers file must be inherited.
	Defaults:${RULE_USER} !requiretty
EOF

# Refuse to install a rule that sudo itself rejects.
if visudo -cf "$tmp" >/dev/null 2>&1; then
	install -o root -g root -m 0440 "$tmp" "$SUDOERS"
else
	echo "generated sudoers rule is invalid:" >&2
	visudo -cf "$tmp" >&2 || true
	exit 1
fi

echo "==> verifying"
visudo -c "$SUDOERS" >/dev/null

# The sudoers rule is only safe while the helper is root-owned and not writable
# by group or other. Check that with stat, NOT `find -writable`: this installer
# runs as root, and root bypasses DAC permission checks, so `-writable` reports
# a perfectly correct 0755 root-owned file as writable and throws a false alarm.
check_secure() {
	local path=$1 want_mode=$2 owner mode
	owner=$(stat -c %u "$path")
	mode=$(stat -c %a "$path")
	if [[ $owner != 0 ]] || (($(8#$mode & 8#022) != 0)); then
		echo "ERROR: $path must be root-owned and not group/other writable." >&2
		echo "       got owner uid=$owner mode=$mode" >&2
		return 1
	fi
	[[ $mode == "$want_mode" ]] || {
		echo "NOTE: $path is mode $mode, expected $want_mode" >&2
	}
}

check_secure "$DST" 755
check_secure "$SUDOERS" 440

echo
echo "installed:"
echo "  $DST          (root:root 0755)"
echo "  $SUDOERS  (root:root 0440, allows: on, off)"
echo
echo "test it:"
echo "  sudo $DST off && sudo $DST on"
