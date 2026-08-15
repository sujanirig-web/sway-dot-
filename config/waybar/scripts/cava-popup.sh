#!/bin/bash

cava -p ~/.config/waybar/cava.conf | while read -r line; do
    if [ -z "$line" ]; then
        continue
    fi

    if echo "$line" | grep -q '[1-9]'; then
        echo "{\"text\":\"$line\", \"class\":\"active\"}"
    else
        echo "{\"text\":\"\", \"class\":\"hidden\"}"
    fi
done
