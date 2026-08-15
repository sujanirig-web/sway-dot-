#!/bin/bash

# Clean up cava on exit
trap "pkill -x cava" EXIT

# Create a temporary config for waybar output
cat <<EOF > /tmp/cava_config
[general]
bars = 12
sleep_timer = 5

[output]
method = raw
raw_target = /dev/stdout
data_format = ascii
ascii_max_range = 7
EOF

# Run cava and translate its output to bars
cava -p /tmp/cava_config | while read -r line; do
    echo "$line" | sed 's/;//g' | tr '01234567' ' ▂▃▄▅▆▇█'
done
