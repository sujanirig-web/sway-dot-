#!/bin/bash
if pgrep -f "fast_rgb.sh" > /dev/null; then
    pkill -f "fast_rgb.sh"
    pkill -f "sleep 0.2"
    brightnessctl --device='*::scrolllock' set 0 >/dev/null 2>&1
else
    /home/sagiri/fast_rgb.sh &
fi
