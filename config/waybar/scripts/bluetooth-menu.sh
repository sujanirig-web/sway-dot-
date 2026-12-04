#!/usr/bin/env bash
# bluetooth-menu.sh — Waybar Bluetooth control panel (fuzzel menu).
#
#   bluetooth-menu.sh            interactive menu (power, scan, connect)
#   bluetooth-menu.sh --toggle   flip adapter power (bound to right-click)
#   bluetooth-menu.sh --print    print the menu entries (debug / testing)
#
# Design notes:
#  - Reads BlueZ cache only, so the menu opens instantly. Scanning is explicit.
#  - One `bluetoothctl info` call per refresh instead of one per device.
#  - Rebuilds the menu after every action, so state is always visible.

set -uo pipefail
export LC_ALL=C

MENU_CONFIG="${XDG_CONFIG_HOME:-$HOME/.config}/fuzzel/bluetooth.ini"
SCAN_SECONDS=10

have() { command -v "$1" >/dev/null 2>&1; }

declare -A D_NAME D_PAIRED D_CONNECTED D_ICON D_BATTERY

# ---------------------------------------------------------------- state ----

load_state() {
    POWERED=no
    AVAILABLE=no

    local show
    show=$(timeout 3 bluetoothctl show 2>/dev/null) || show=""
    if [[ -n $show ]]; then
        AVAILABLE=yes
        [[ $show == *"Powered: yes"* ]] && POWERED=yes
    fi

    D_NAME=(); D_PAIRED=(); D_CONNECTED=(); D_ICON=(); D_BATTERY=()

    # BlueZ's cache: "Device <mac> <name>". Reading this first keeps the menu
    # instant; per-device `info` calls then fill in state and battery.
    local mac name line key val
    local -a macs=()
    while read -r _ mac name; do
        [[ $mac =~ ^[0-9A-Fa-f:]{17}$ ]] || continue
        macs+=("$mac")
        D_NAME[$mac]=$name
        D_PAIRED[$mac]=no
        D_CONNECTED[$mac]=no
        D_ICON[$mac]=""
        D_BATTERY[$mac]=""
    done < <(timeout 5 bluetoothctl devices 2>/dev/null)

    for mac in "${macs[@]}"; do
        while IFS= read -r line; do
            line=${line%$'\r'}
            key=${line#"${line%%[![:space:]]*}"}
            case $key in
                "Paired: "*)    D_PAIRED[$mac]=${key#Paired: } ;;
                "Connected: "*) D_CONNECTED[$mac]=${key#Connected: } ;;
                "Icon: "*)      D_ICON[$mac]=${key#Icon: } ;;
                "Battery Percentage: "*)
                    val=${key##*\(}
                    D_BATTERY[$mac]=${val%\)}
                    ;;
            esac
        done < <(timeout 4 bluetoothctl info "$mac" 2>/dev/null)
    done
}

device_icon() {
    case ${1,,} in
        *headset*|*headphone*|*audio*|*speaker*) printf '󰋋' ;;
        *keyboard*)                             printf '󰌌' ;;
        *mouse*|*trackpad*)                     printf '󰍽' ;;
        *phone*|*smartphone*)                   printf '󰏲' ;;
        *gamepad*|*joystick*)                   printf '󰊗' ;;
        *)                                      printf '󰂯' ;;
    esac
}

# ---------------------------------------------------------------- menu -----

build_menu() {
    if [[ $AVAILABLE != yes ]]; then
        printf '󰂲  Bluetooth adapter unavailable\n'
        return
    fi

    if [[ $POWERED == yes ]]; then
        printf '󰂲  Turn Bluetooth off\n'
        printf '󰑐  Scan for nearby devices (10s)\n'
    else
        printf '󰂯  Turn Bluetooth on\n'
        return
    fi

    local mac display status prio icon
    local -a rows=()
    for mac in "${!D_NAME[@]}"; do
        icon=$(device_icon "${D_ICON[$mac]:-}${D_NAME[$mac]}")
        if [[ ${D_CONNECTED[$mac]:-no} == yes ]]; then
            status="Connected"
            [[ -n ${D_BATTERY[$mac]:-} ]] && status+=" · ${D_BATTERY[$mac]}%"
            prio=0
        elif [[ ${D_PAIRED[$mac]:-no} == yes ]]; then
            status="Paired"
            prio=1
        else
            status="Available"
            prio=2
        fi
        display="$icon  ${D_NAME[$mac]:-$mac}  ·  $status  $mac"
        rows+=("$prio"$'\t'"$display")
    done

    ((${#rows[@]})) || return 0
    printf '%s\n' "${rows[@]}" | sort -t$'\t' -k1,1n -k2,2f | cut -f2-
}

pick_entry() {
    local prompt="󰂯  "
    [[ ${SCAN_ACTIVE:-0} -eq 1 ]] && prompt="󰑐  "
    local -a args=(--dmenu --prompt="$prompt")
    [[ -f $MENU_CONFIG ]] && args+=(--config "$MENU_CONFIG")
    if have fuzzel; then
        fuzzel "${args[@]}"
    elif have wofi; then
        wofi --dmenu --prompt="Bluetooth" --width 620 --lines 14
    elif have rofi; then
        rofi -dmenu -p "Bluetooth" -l 14 -i
    else
        dmenu -p "Bluetooth" -l 14 -i
    fi
}

# --------------------------------------------------------------- actions ---

default_audio_sink() {
    have pactl || return 0
    local mac=$1 prefix sink i
    prefix="bluez_output.${mac//:/_}"
    for i in {1..20}; do
        sink=$(pactl list short sinks 2>/dev/null | awk -v p="$prefix" '$2 ~ p {print $2; exit}')
        [[ -n $sink ]] && break
        sleep 0.25
    done
    [[ -n ${sink:-} ]] && pactl set-default-sink "$sink" >/dev/null 2>&1
}

restore_speakers() {
    have pactl || return 0
    local mac=$1 cur fallback
    cur=$(pactl get-default-sink 2>/dev/null) || return 0
    [[ $cur == "bluez_output.${mac//:/_}"* ]] || return 0
    fallback=$(pactl list short sinks 2>/dev/null | awk '$2 !~ /^bluez_/ {print $2; exit}')
    [[ -n $fallback ]] && pactl set-default-sink "$fallback" >/dev/null 2>&1
}

toggle_power() {
    load_state
    if [[ $POWERED == yes ]]; then
        timeout 10 bluetoothctl power off >/dev/null 2>&1
    else
        timeout 10 bluetoothctl power on >/dev/null 2>&1
    fi
}

# BlueZ drops unpaired devices shortly after discovery stops, so keep a
# bluetoothctl session running (discovery on) while the results menu is open.
SCAN_PID=""
SCAN_ACTIVE=0
SCAN_UI_PID=""

start_scan() {
    stop_scan
    coproc BTSCAN { bluetoothctl >/dev/null 2>&1; }
    SCAN_PID=$BTSCAN_PID
    SCAN_ACTIVE=1
    printf 'scan on\n' >&"${BTSCAN[1]}" 2>/dev/null || true
}

stop_scan() {
    if [[ ${SCAN_ACTIVE:-0} -eq 1 && -n ${SCAN_PID:-} ]]; then
        printf 'scan off\nquit\n' >&"${BTSCAN[1]}" 2>/dev/null || true
        local i
        for i in {1..20}; do
            kill -0 "$SCAN_PID" 2>/dev/null || break
            sleep 0.05
        done
        kill "$SCAN_PID" 2>/dev/null || true
        wait "$SCAN_PID" 2>/dev/null || true
    fi
    [[ -n ${SCAN_UI_PID:-} ]] && kill "$SCAN_UI_PID" 2>/dev/null
    SCAN_UI_PID=""
    SCAN_ACTIVE=0
    SCAN_PID=""
}

handle_entry() {
    local sel=$1 mac paired connected icon

    if [[ $sel == *"Turn Bluetooth off"* ]]; then
        timeout 10 bluetoothctl power off >/dev/null 2>&1
        return
    fi
    if [[ $sel == *"Turn Bluetooth on"* ]]; then
        timeout 10 bluetoothctl power on >/dev/null 2>&1
        sleep 1
        return
    fi

    mac=$(grep -oE '([0-9A-Fa-f]{2}:){5}[0-9A-Fa-f]{2}' <<<"$sel" | tail -n1)
    [[ -z $mac ]] && return

    paired=${D_PAIRED[$mac]:-no}
    connected=${D_CONNECTED[$mac]:-no}
    icon=${D_ICON[$mac]:-}

    if [[ $connected == yes ]]; then
        timeout 12 bluetoothctl --timeout 8 disconnect "$mac" >/dev/null 2>&1
        restore_speakers "$mac"
        return
    fi

    if [[ $paired != yes ]]; then
        timeout 30 bluetoothctl --agent NoInputNoOutput --timeout 20 pair "$mac" >/dev/null 2>&1
        timeout 10 bluetoothctl --timeout 6 trust "$mac" >/dev/null 2>&1
    fi
    timeout 22 bluetoothctl --timeout 15 connect "$mac" >/dev/null 2>&1

    [[ $icon == *audio* || $icon == *headset* || $icon == *headphone* || $icon == *speaker* ]] \
        && default_audio_sink "$mac"
}

# ------------------------------------------------------------------ main ---

case ${1:-} in
    --toggle) toggle_power; exit 0 ;;
    --print)
        load_state
        build_menu
        exit 0
        ;;
    --help|-h)
        sed -n '2,9p' "$0"
        exit 0
        ;;
esac

if ! have bluetoothctl; then
    printf 'bluetoothctl not found\n' >&2
    exit 1
fi

trap 'stop_scan' EXIT

while :; do
    load_state
    mapfile -t menu < <(build_menu)
    ((${#menu[@]})) || break
    sel=$(printf '%s\n' "${menu[@]}" | pick_entry) || break
    [[ -z ${sel:-} ]] && break

    if [[ $sel == *"Scan for nearby devices"* ]]; then
        start_scan
        if have zenity; then
            zenity --progress --pulsate --auto-close --no-cancel \
                --title="Bluetooth" --text="Scanning for nearby devices…" \
                --width=320 >/dev/null 2>&1 &
            SCAN_UI_PID=$!
        fi
        sleep "$SCAN_SECONDS"
        [[ -n ${SCAN_UI_PID:-} ]] && kill "$SCAN_UI_PID" 2>/dev/null
        SCAN_UI_PID=""
        continue
    fi

    stop_scan
    handle_entry "$sel"
done
