#!/bin/bash
while true; do
    /usr/bin/brightnessctl --device='*::scrolllock' set 1 >/dev/null 2>&1
    sleep 5
done
