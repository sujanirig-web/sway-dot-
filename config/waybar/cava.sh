#!/bin/bash

last_active=$(date +%s)

cleanup() {
    exit 0
}

trap cleanup SIGPIPE SIGTERM SIGINT

/usr/bin/cava -p <(
cat <<'EOF'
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
) 2>/dev/null | while IFS= read -r line; do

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
        printf '{"text":"","class":"cava-hidden"}\n'
    else
        printf '{"text":"%s","class":"cava-active"}\n' "$output"
    fi

done
