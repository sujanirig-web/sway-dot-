#!/usr/bin/env bash
# install-recover.sh — install the RT3290 cold-boot Bluetooth recovery watchdog.
# Run it as your normal user; it re-executes itself with sudo.
set -euo pipefail

if [ "${EUID:-$(id -u)}" -ne 0 ]; then
    exec sudo -- bash "$0" "$@"
fi

here=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)

install -Dm755 "$here/rtbt-recover" /usr/local/bin/rtbt-recover
install -Dm644 "$here/rtbt-recover.service" /etc/systemd/system/rtbt-recover.service

systemctl daemon-reload
systemctl enable rtbt-recover.service

echo
echo "Installed and enabled. Running one health check now (it can take ~10s)..."
systemctl start rtbt-recover.service || true
echo
systemctl status rtbt-recover.service --no-pager || true
echo
journalctl -t rtbt-recover -b --no-pager | tail -5 || true
