#!/bin/bash

last_active=$(date +%s)

CONFIG=$(mktemp /tmp/cava-waybar.XXXXXX.conf)

cat > "$CONFIG" <<'EOF'
[general]
bars = 16
framerate = 15

[input]
method = pulse
source = auto

[output]
method = raw
raw_target = /dev/stdout
data_format = ascii
ascii_max_range = 8

[smoothing]
monstercat = 1
waves = 0
noise_reduction = 0.77
EOF

# Kill orphaned cava instances left behind by a previous waybar restart
# (their parent is init, meaning nobody owns them anymore)
for pid in $(pgrep -x cava); do
    if [ "$(ps -o ppid= -p "$pid" | tr -d ' ')" = "1" ]; then
        kill "$pid" 2>/dev/null
    fi
done

cleanup() {
    [ -n "$CAVA_PID" ] && kill "$CAVA_PID" 2>/dev/null
    rm -f "$CONFIG"
    exit 0
}

trap cleanup INT TERM HUP EXIT

# Supervisor loop: if cava crashes or exits, hide the module and
# restart it after a short delay instead of leaving a frozen frame.
while :; do
    # coproc lets us capture cava's PID reliably (a plain pipeline would
    # detach it into a subshell we can't kill)
    coproc CAVA { /usr/bin/cava -p "$CONFIG" 2>/dev/null; }
    CAVA_PID=$CAVA_PID

    while IFS= read -r line <&"${CAVA[0]}"; do

        output=""
        active=0

        IFS=';' read -ra bars <<< "$line"

        for value in "${bars[@]}"; do
            case "$value" in
                0)
                    output+="▁"
                    ;;
                1)
                    output+="▂"
                    ;;
                2)
                    output+="▃"
                    active=1
                    ;;
                3)
                    output+="▄"
                    active=1
                    ;;
                4)
                    output+="▅"
                    active=1
                    ;;
                5)
                    output+="▆"
                    active=1
                    ;;
                6)
                    output+="▇"
                    active=1
                    ;;
                7|8)
                    output+="█"
                    active=1
                    ;;
                *)
                    output+="▁"
                    ;;
            esac
        done

        now=$(date +%s)

        if [ "$active" -eq 1 ]; then
            last_active="$now"
        fi

        silent_time=$((now - last_active))

        if [ "$silent_time" -ge 10 ]; then
            printf '{"text":"▁▁▁▁▁▁▁▁▁▁▁▁▁▁▁▁","class":"cava-hidden"}\n'
        else
            printf '{"text":"%s","class":"cava-active"}\n' "$output"
        fi

    done

# inner loop ended: cava died / EOF — hide the module instead of
# leaving a frozen frame, then respawn cava
cava_fd=${CAVA[0]}
exec {cava_fd}<&-
kill "$CAVA_PID" 2>/dev/null
wait "$CAVA_PID" 2>/dev/null

printf '{"text":"","class":"cava-hidden"}\n'
sleep 2

done
