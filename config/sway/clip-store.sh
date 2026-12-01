#!/bin/sh
# stdin (a clipboard change from `wl-paste --watch`) -> cliphist history.
exec cliphist store
