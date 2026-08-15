#!/bin/bash

# Find your LED device
LED=$(brightnessctl -l | grep -oP "input\d+::scrolllock" | head -n 1)

# Function to turn light ON/OFF
on() { brightnessctl --device="$LED" set 1 >/dev/null 2>&1; }
off() { brightnessctl --device="$LED" set 0 >/dev/null 2>&1; }

# Start with light ON
on

# Monitor keyboard events
# Every time a key is pressed, it turns OFF and resets a timer
libinput debug-events | while read -r line; do
    if echo "$line" | grep -q "KEYBOARD_KEY"; then
        off
        # Use a subshell timer to turn it back on after 0.2 seconds of silence
        (
            sleep 0.2
            on
        ) &
        # Kill previous timers so they don't fight
        PID=$!
        sleep 0.01 
        kill $(pgrep -f "sleep 0.2") 2>/dev/null
    fi
done
