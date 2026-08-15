#!/bin/sh

# Read the GPU usage snapshot via sudo
json=$(sudo intel_gpu_top -J -n 1 2>/dev/null)

if [ -z "$json" ]; then
    echo "0%"
    exit 0
fi

# Extract the overall Render/3D engine load from the global 'engines' block
usage=$(echo "$json" | grep -A 4 '"engines":' | grep '"Render/3D"' -A 1 | grep '"busy"' | awk -F: '{print $2}' | tr -d ' ,')

if [ -n "$usage" ]; then
    # Round it to a clean whole number
    printf "%.0f%%\n" "$usage"
else
    echo "0%"
fi
