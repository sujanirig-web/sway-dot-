#!/bin/sh
# Mirror a new primary selection (highlighted text) into the regular
# clipboard, so Ctrl+V / Ctrl+Shift+V always paste the newest selection.
# Empty selections are ignored so deselecting never wipes the clipboard.
d=$(cat)
[ -n "$d" ] && printf %s "$d" | wl-copy
