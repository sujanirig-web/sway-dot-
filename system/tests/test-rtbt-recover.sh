#!/usr/bin/env bash
# Tests for system/rtbt-recover. Run: bash system/tests/test-rtbt-recover.sh
set -u

HERE=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
SCRIPT=${SCRIPT:-"$HERE/../rtbt-recover"}
TMP=$(mktemp -d)
trap 'rm -rf "$TMP"' EXIT

fail=0
check() {
    local name=$1 want=$2 got=$3
    if [ "$want" = "$got" ]; then
        echo "ok   - $name"
    else
        echo "FAIL - $name (want $want, got $got)"
        fail=1
    fi
}

mkdir -p "$TMP/bin"
cat > "$TMP/bin/bluetoothctl" <<'EOF'
#!/usr/bin/env bash
state=$(cat "$FAKE_STATE" 2>/dev/null || echo missing)
case "${1:-}" in
    show)
        case "$state" in
            ok)   printf 'Controller AA:BB:CC:DD:EE:FF (public)\n\tPowered: yes\n' ;;
            off)  printf 'Controller AA:BB:CC:DD:EE:FF (public)\n\tPowered: no\n' ;;
            *)    echo "No default controller available"; exit 1 ;;
        esac
        ;;
    power)
        [ "${2:-}" = on ] || exit 0
        if [ "$state" = off ] && [ "${FAKE_POWER_ON:-ok}" = ok ]; then
            echo ok > "$FAKE_STATE"
        else
            exit 1
        fi
        ;;
esac
exit 0
EOF
cat > "$TMP/bin/systemctl" <<'EOF'
#!/usr/bin/env bash
echo "$*" >> "$FAKE_CTL_LOG"
if [ -n "${FAKE_AFTER_RESTART:-}" ]; then
    echo "$FAKE_AFTER_RESTART" > "$FAKE_STATE"
fi
exit 0
EOF
cat > "$TMP/bin/rfkill" <<'EOF'
#!/usr/bin/env bash
if [ "${FAKE_RFKILL_BLOCKED:-0}" = 1 ]; then
    echo -e "\tSoft blocked: yes"
else
    echo -e "\tSoft blocked: no"
fi
exit 0
EOF
cat > "$TMP/bin/logger" <<'EOF'
#!/usr/bin/env bash
echo "$*" >> "$FAKE_LOG"
exit 0
EOF
chmod +x "$TMP/bin/"*

run() {
    local initial=$1; shift
    export FAKE_STATE="$TMP/state" FAKE_CTL_LOG="$TMP/ctl.log" FAKE_LOG="$TMP/log"
    echo "$initial" > "$FAKE_STATE"
    : > "$FAKE_CTL_LOG"; : > "$FAKE_LOG"
    PATH="$TMP/bin:$PATH" START_DELAY=0 RETRY_DELAY=0 "$@" bash "$SCRIPT"
    rc=$?
}

reset_env() {
    unset FAKE_POWER_ON FAKE_AFTER_RESTART FAKE_RFKILL_BLOCKED
}

# 1. Healthy adapter: no restart, exit 0
reset_env
run ok
check "healthy adapter exits 0" 0 "$rc"
check "healthy adapter does not restart services" 0 "$(grep -c restart "$TMP/ctl.log" 2>/dev/null || true)"

# 2. Missing controller, recovers once after restart
reset_env
export FAKE_AFTER_RESTART=ok
run missing
check "missing controller recovers after restart" 0 "$rc"
check "missing controller restarts once" 1 "$(grep -c restart "$TMP/ctl.log")"

# 3. Missing controller that never recovers: 3 restarts, exit 1
reset_env
run missing
check "dead controller exits non-zero" 1 "$rc"
check "dead controller retries 3 times" 3 "$(grep -c restart "$TMP/ctl.log" 2>/dev/null || true)"

# 4. Powered off but power-on works: no restart
reset_env
run off
check "power off is turned on" 0 "$rc"
check "power on avoids service restart" 0 "$(grep -c restart "$TMP/ctl.log" 2>/dev/null || true)"

# 5. Powered off and power-on fails, restart fixes it
reset_env
export FAKE_POWER_ON=fail FAKE_AFTER_RESTART=ok
run off
check "failed power on recovers via restart" 0 "$rc"

# 6. rfkill blocked: leave it alone
reset_env
export FAKE_RFKILL_BLOCKED=1
run missing
check "rfkill blocked exits 0" 0 "$rc"
check "rfkill blocked does not restart" 0 "$(grep -c restart "$TMP/ctl.log" 2>/dev/null || true)"

exit "$fail"
