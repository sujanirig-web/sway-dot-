#!/bin/bash
# Get data from zramctl in megabytes
stats=$(zramctl --bytes --output DATA,COMPR --noheadings)
read -r raw compressed <<< "$stats"

# Convert to MB (rounded)
raw_mb=$((raw / 1024 / 1024))
comp_mb=$((compressed / 1024 / 1024))

# Output for Waybar
if [ "$raw_mb" -gt 0 ]; then
    echo "{\"text\": \" ${raw_mb}MB  ${comp_mb}MB\", \"tooltip\": \"zram: ${raw_mb}MB squished to ${comp_mb}MB\"}"
else
    echo "{\"text\": \" Empty\", \"tooltip\": \"zram is active but idle\"}"
fi
