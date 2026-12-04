# System setup — Ralink RT3290 Bluetooth

The RT3290 (`1814:3298`) is **not** handled by `btusb`. It needs the
out-of-tree `rtbth` kernel module plus the `rtbt` HCI daemon so that BlueZ
sees an `hci0` controller. `rtbt.service` wires that up at boot.

## Requirements

- `rtbth` kernel module (out-of-tree, not included here)
- patched `/usr/bin/rtbt` daemon (not included here)
- BlueZ (`bluez`, `bluez-utils`)
- `AutoEnable=true` in `/etc/bluetooth/main.conf` so the adapter powers on

## Install

```bash
sudo install -Dm644 system/rtbt.service /etc/systemd/system/rtbt.service
sudo systemctl daemon-reload
sudo systemctl enable --now rtbt.service bluetooth.service
```

Verify:

```bash
systemctl is-enabled rtbt.service bluetooth.service
bluetoothctl show          # expects an hci0 controller, Powered: yes
rfkill list bluetooth      # must not be soft/hard blocked
```

If Bluetooth dies after suspend:

```bash
sudo systemctl restart rtbt.service bluetooth.service
```

## Waybar controls

- left-click: `~/.config/waybar/scripts/bluetooth-panel.py` (GTK3 panel)
- middle-click: `~/.config/waybar/scripts/bluetooth-menu.sh` (fuzzel fallback)
- right-click: `bluetooth-menu.sh --toggle` (power on/off)
