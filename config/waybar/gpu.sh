#!/bin/sh

# Read the GPU usage snapshot via sudo (cached to avoid hammering)
CACHE="/tmp/waybar-gpu-cache"
TTL=2

if [ -f "$CACHE" ]; then
    now=$(date +%s)
    mtime=$(stat -c %Y "$CACHE" 2>/dev/null || echo 0)
    if [ $((now - mtime)) -le $TTL ]; then
        cat "$CACHE"
        exit 0
    fi
fi

# Read the GPU usage snapshot via sudo
json=$(timeout 3 sudo intel_gpu_top -J -n 1 2>/dev/null)

if [ -z "$json" ]; then
    if [ -f "$CACHE" ]; then
        cat "$CACHE"
        exit 0
    fi
    printf "0%%\n" > "$CACHE"
    cat "$CACHE"
    exit 0
fi

# Extract the overall Render/3D engine load from the global 'engines' block
usage=$(echo "$json" | grep -A 4 '"engines":' | grep '"Render/3D"' -A 1 | grep '"busy"' | awk -F: '{print $2}' | tr -d ' ,')

if [ -n "$usage" ]; then
    # Round it to a clean whole number
    out=$(printf "%.0f%%\n" "$usage")
    printf "%s\n" "$out" > "$CACHE"
    printf "%s\n" "$out"
else
    if [ -f "$CACHE" ]; then
        cat "$CACHE"
        exit 0
    fi
    printf "0%%\n" > "$CACHE"
    cat "$CACHE"
fi
