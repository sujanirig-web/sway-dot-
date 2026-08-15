#!/bin/sh

# Clear Wayland variables so they don't confuse X11 apps
unset WAYLAND_DISPLAY
unset XDG_RUNTIME_DIR

# Fix permissions for the session
if [ -z "$DBUS_SESSION_BUS_ADDRESS" ]; then
    eval $(dbus-launch --sh-syntax --exit-with-session)
fi

# Start Fluxbox
exec startfluxbox
