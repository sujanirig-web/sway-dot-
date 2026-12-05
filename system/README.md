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
sudo install -Dm755 system/rtbt-recover /usr/local/bin/rtbt-recover
sudo install -Dm644 system/rtbt-recover.service /etc/systemd/system/rtbt-recover.service
sudo systemctl daemon-reload
sudo systemctl enable --now rtbt.service bluetooth.service
sudo systemctl enable rtbt-recover.service
```

Verify:

```bash
systemctl is-enabled rtbt.service bluetooth.service rtbt-recover.service
bluetoothctl show          # expects an hci0 controller, Powered: yes
rfkill list bluetooth      # must not be soft/hard blocked
```

## Cold-boot recovery (intermittent)

Every so often a cold power-on loses a race between the HCI open and the
controller firmware in the out-of-tree stack, and the adapter never powers
on. The journal shows:

```text
Bluetooth: hci0: command 0x0c52 tx timeout
Bluetooth: hci0: Opcode 0x0c52 failed: -110
```

`rtbt-recover.service` runs once at boot, checks for a powered controller,
and if it is missing/off tries `bluetoothctl power on`, then restarts
`rtbt.service` and `bluetooth.service` (up to 3 attempts). It skips the
recovery when rfkill is blocking Bluetooth.

The unit tests use fake `bluetoothctl`/`systemctl` binaries:

```bash
bash system/tests/test-rtbt-recover.sh
```

If Bluetooth dies after suspend:

```bash
sudo systemctl restart rtbt.service bluetooth.service
```

## Waybar controls

- left-click: `~/.config/waybar/scripts/bluetooth-panel.py` (GTK3 panel)
- middle-click: `~/.config/waybar/scripts/bluetooth-menu.sh` (fuzzel fallback)
- right-click: `bluetooth-menu.sh --toggle` (power on/off)
