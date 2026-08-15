#!/bin/bash

# Find your scrolllock device automatically
DEVICE=$(brightnessctl -l | grep -oP "input\d+::scrolllock" | head -n 1)

# Function to turn ON
on() { brightnessctl --device="$DEVICE" set 1 >/dev/null 2>&1; }
# Function to turn OFF
off() { brightnessctl --device="$DEVICE" set 0 >/dev/null 2>&1; }

# Start by turning it ON
on

# Use swayidle to detect activity
# When idle for 0.1s -> ON
# When you move/type (resume) -> OFF
exec swayidle -w \
    timeout 1 "brightnessctl --device='$DEVICE' set 1" \
    resume "brightnessctl --device='$DEVICE' set 0"
