#!/usr/bin/env python3
"""bluetooth-panel.py — iPhone-style Bluetooth panel for the Waybar module.

Opened by clicking the Waybar bluetooth icon. A rounded popover slides under
the bar, lists paired devices and nearby devices, and lets you connect,
disconnect and power the adapter on/off — like the iPhone Bluetooth screen.

Design goals (low-end laptop):
  * GTK3 + gtk-layer-shell (GTK3 is already loaded by Waybar; no GTK4).
  * No polling: everything is driven by BlueZ D-Bus signals.
  * Single instance: clicking the icon again closes the open panel.
  * Process exits when the panel closes, so it costs nothing while hidden.
  * Discovery runs only while the panel is open, and stops on close.

Modes:
  bluetooth-panel.py            open the panel (or close it if already open)
  bluetooth-panel.py --dump     print adapter/devices (debug, no GUI)
  bluetooth-panel.py --help
"""

from __future__ import annotations

import os
import signal
import sys
import time
from typing import Callable, Optional

import gi

gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
gi.require_version("GtkLayerShell", "0.1")
gi.require_version("GLibUnix", "2.0")

from gi.repository import (  # noqa: E402
    Gdk,
    Gio,
    GLib,
    GLibUnix,
    Gtk,
    GtkLayerShell,
    Pango,
)

APP_ID = "org.sagiri.BluetoothPanel"
CLOSE_STAMP = os.path.join(GLib.get_user_runtime_dir(), "bluetooth-panel.last-close")
DEBUG = os.environ.get("BT_PANEL_DEBUG") == "1"


def log(*args) -> None:
    if DEBUG:
        print("[bt-panel]", *args, file=sys.stderr, flush=True)

BUS_NAME = "org.bluez"
OM_IFACE = "org.freedesktop.DBus.ObjectManager"
PROPS_IFACE = "org.freedesktop.DBus.Properties"
ADAPTER_IFACE = "org.bluez.Adapter1"
DEVICE_IFACE = "org.bluez.Device1"
BATTERY_IFACE = "org.bluez.Battery1"

DBUS_TIMEOUT = 30_000
PANEL_WIDTH = 366          # inner card width (window adds a small shadow margin)
MAX_LIST_HEIGHT = 430      # device list scrolls beyond this

# BlueZ "Icon" property -> symbolic icon shipped by the icon theme.
ICON_MAP = {
    "audio-card": "audio-card-symbolic",
    "audio-headset": "audio-headset-symbolic",
    "audio-headphones": "audio-headphones-symbolic",
    "camera-photo": "camera-photo-symbolic",
    "camera-video": "camera-video-symbolic",
    "computer": "computer-symbolic",
    "input-gaming": "input-gaming-symbolic",
    "input-keyboard": "input-keyboard-symbolic",
    "input-mouse": "input-mouse-symbolic",
    "input-tablet": "input-tablet-symbolic",
    "modem": "modem-symbolic",
    "multimedia-player": "multimedia-player-symbolic",
    "network-wireless": "network-wireless-symbolic",
    "phone": "phone-symbolic",
    "printer": "printer-symbolic",
    "scanner": "scanner-symbolic",
    "video-display": "video-display-symbolic",
}
AUDIO_ICONS = {"audio-card", "audio-headset", "audio-headphones"}
AUDIO_WORDS = ("buds", "headphone", "headset", "speaker", "airpods", "earbud")

CSS = b"""
* {
    font-family: "Noto Sans", sans-serif;
}

window.bt-window,
window.bt-backdrop {
    background: transparent;
}

.bt-backdrop-box {
    background: transparent;
}

.bt-card {
    margin: 10px;
    padding: 16px 16px 12px 16px;
    background-color: rgba(24, 23, 31, 0.97);
    border: 1px solid rgba(203, 166, 247, 0.16);
    border-radius: 20px;
    box-shadow: 0 12px 34px rgba(0, 0, 0, 0.55);
}

.bt-title {
    font-size: 19px;
    font-weight: 700;
    color: #f6f3ff;
}

.bt-subtitle {
    font-size: 11px;
    color: rgba(255, 255, 255, 0.42);
}

.bt-section {
    font-size: 10px;
    font-weight: 700;
    color: rgba(255, 255, 255, 0.45);
}

.bt-group {
    background-color: rgba(255, 255, 255, 0.045);
    border-radius: 14px;
}

button.bt-row {
    padding: 9px 12px;
    background-color: transparent;
    border: none;
    border-radius: 13px;
    box-shadow: none;
    min-height: 38px;
}

button.bt-row:hover {
    background-color: rgba(255, 255, 255, 0.075);
}

button.bt-row:active {
    background-color: rgba(203, 166, 247, 0.20);
}

.bt-icon {
    border-radius: 11px;
    background-color: rgba(203, 166, 247, 0.15);
    color: #cba6f7;
}

.bt-name {
    font-size: 13.5px;
    font-weight: 600;
    color: #f2f0f7;
}

.bt-sub {
    font-size: 11px;
    color: rgba(255, 255, 255, 0.45);
}

.bt-ok {
    color: #cba6f7;
}

.bt-err {
    color: #f38ba8;
}

.bt-batt {
    font-size: 11px;
    color: rgba(255, 255, 255, 0.60);
}

.bt-check {
    color: #cba6f7;
}

.bt-spinner {
    color: #cba6f7;
}

.bt-line {
    background-color: rgba(255, 255, 255, 0.055);
    margin-left: 14px;
    margin-right: 14px;
}

.bt-off-icon {
    color: rgba(255, 255, 255, 0.30);
}

.bt-off-title {
    font-size: 14px;
    font-weight: 600;
    color: rgba(255, 255, 255, 0.78);
}

.bt-off-text {
    font-size: 11px;
    color: rgba(255, 255, 255, 0.38);
}

button.bt-close {
    background-color: transparent;
    border: none;
    border-radius: 9px;
    padding: 4px;
    min-width: 0;
    min-height: 0;
    color: rgba(255, 255, 255, 0.45);
}

button.bt-close:hover {
    background-color: rgba(255, 255, 255, 0.10);
    color: #ffffff;
}

button.bt-link {
    background-color: transparent;
    border: none;
    padding: 2px 4px;
    min-height: 0;
    font-size: 10.5px;
    color: rgba(203, 166, 247, 0.80);
}

button.bt-link:hover {
    color: #cba6f7;
}

switch {
    background-color: rgba(255, 255, 255, 0.16);
    border-radius: 14px;
    min-width: 42px;
    min-height: 24px;
}

switch:checked {
    background-color: #cba6f7;
}

switch slider {
    background-color: #ffffff;
    border-radius: 50%;
    min-width: 18px;
    min-height: 18px;
    margin: 3px;
}

switch:disabled {
    opacity: 0.4;
}
"""


def unpack_props(props: dict) -> dict:
    # GVariant.unpack() already recurses into contained variants, but accept
    # raw variants too so the helpers are safe in both contexts.
    return {
        key: value.unpack() if hasattr(value, "unpack") else value
        for key, value in props.items()
    }


def device_name(props: dict) -> str:
    return (
        props.get("Alias")
        or props.get("Name")
        or props.get("Address")
        or "Unknown device"
    )


def icon_for(props: dict) -> str:
    icon = (props.get("Icon") or "").lower()
    if icon in ICON_MAP:
        return ICON_MAP[icon]
    name = device_name(props).lower()
    if any(word in name for word in AUDIO_WORDS):
        return "audio-headset-symbolic"
    return "bluetooth-symbolic"


def is_audio(props: dict) -> bool:
    icon = (props.get("Icon") or "").lower()
    if icon in AUDIO_ICONS:
        return True
    name = device_name(props).lower()
    return any(word in name for word in AUDIO_WORDS)


class BluetoothApp(Gtk.Application):
    # ------------------------------------------------------------------ setup

    def __init__(self) -> None:
        super().__init__(application_id=APP_ID)

        self.bus: Optional[Gio.DBusConnection] = None
        self.adapter_path: Optional[str] = None
        self.adapter: dict = {}
        self.devices: dict[str, dict] = {}
        self.battery: dict[str, int] = {}

        self.busy: dict[str, str] = {}
        self.fail: dict[str, str] = {}

        self.window: Optional[Gtk.Window] = None
        self.backdrop: Optional[Gtk.Window] = None
        self.body: Optional[Gtk.Box] = None
        self.scroll: Optional[Gtk.ScrolledWindow] = None
        self.power_switch: Optional[Gtk.Switch] = None
        self._sync_switch = False

        self._rebuild_pending = False
        self._closing = False
        self._want_discovery = False
        self._discovery_on = False
        self._power_busy = False
        self._dbus_error: Optional[str] = None

    def do_startup(self) -> None:  # noqa: N802 (GObject naming)
        Gtk.Application.do_startup(self)
        self._install_css()

        try:
            self.bus = Gio.bus_get_sync(Gio.BusType.SYSTEM, None)
        except GLib.Error as exc:
            self._dbus_error = f"System bus unavailable: {exc.message}"
            return

        self._subscribe()
        self._fetch_objects()

        for sig in (signal.SIGTERM, signal.SIGINT):
            GLibUnix.signal_add(GLib.PRIORITY_DEFAULT, sig, self._on_signal)

        self.connect("shutdown", lambda *_: self._stop_discovery())

    def _install_css(self) -> None:
        provider = Gtk.CssProvider()
        provider.load_from_data(CSS)
        screen = Gdk.Screen.get_default()
        if screen is not None:
            Gtk.StyleContext.add_provider_for_screen(
                screen, provider, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION
            )

    # ------------------------------------------------------------- D-Bus glue

    def _subscribe(self) -> None:
        assert self.bus is not None
        self.bus.signal_subscribe(
            BUS_NAME, PROPS_IFACE, "PropertiesChanged", None, None,
            Gio.DBusSignalFlags.NONE, self._on_properties_changed,
        )
        self.bus.signal_subscribe(
            BUS_NAME, OM_IFACE, "InterfacesAdded", None, None,
            Gio.DBusSignalFlags.NONE, self._on_interfaces_added,
        )
        self.bus.signal_subscribe(
            BUS_NAME, OM_IFACE, "InterfacesRemoved", None, None,
            Gio.DBusSignalFlags.NONE, self._on_interfaces_removed,
        )

    def _fetch_objects(self) -> None:
        assert self.bus is not None
        try:
            reply = self.bus.call_sync(
                BUS_NAME, "/", OM_IFACE, "GetManagedObjects",
                None, None, Gio.DBusCallFlags.NONE, 8_000, None,
            )
        except GLib.Error as exc:
            self._dbus_error = f"BlueZ unavailable: {exc.message}"
            return

        data = reply.unpack()
        if isinstance(data, tuple):
            data = data[0]

        self.adapter_path = None
        self.adapter = {}
        self.devices.clear()
        self.battery.clear()

        for path, interfaces in data.items():
            if ADAPTER_IFACE in interfaces:
                self.adapter_path = path
                self.adapter = unpack_props(interfaces[ADAPTER_IFACE])
            if DEVICE_IFACE in interfaces:
                self.devices[path] = unpack_props(interfaces[DEVICE_IFACE])
                if BATTERY_IFACE in interfaces:
                    pct = interfaces[BATTERY_IFACE].get("Percentage")
                    if pct is not None:
                        self.battery[path] = int(pct)

        log("loaded", len(self.devices), "device(s); adapter=", self.adapter_path)

    def _on_properties_changed(self, _conn, _sender, path, _iface, _signal,
                               params, _data=None) -> None:
        iface, changed, _invalidated = params.unpack()
        if not changed:
            return

        if iface == ADAPTER_IFACE and path == self.adapter_path:
            self.adapter.update(unpack_props(changed))
            if "Powered" in changed:
                if not self.adapter.get("Powered"):
                    self._discovery_on = False
                elif self._want_discovery and self._visible:
                    self.start_discovery()
            self.schedule_rebuild()

        elif iface == DEVICE_IFACE:
            props = self.devices.setdefault(path, {})
            props.update(unpack_props(changed))
            self.schedule_rebuild()

        elif iface == BATTERY_IFACE:
            pct = changed.get("Percentage")
            if pct is not None:
                self.battery[path] = int(pct)
                self.schedule_rebuild()

    def _on_interfaces_added(self, _conn, _sender, _path, _iface, _signal,
                             params, _data=None) -> None:
        path, interfaces = params.unpack()
        if ADAPTER_IFACE in interfaces:
            self.adapter_path = path
            self.adapter.update(unpack_props(interfaces[ADAPTER_IFACE]))
        if DEVICE_IFACE in interfaces:
            self.devices[path] = unpack_props(interfaces[DEVICE_IFACE])
        if BATTERY_IFACE in interfaces:
            pct = interfaces[BATTERY_IFACE].get("Percentage")
            if pct is not None:
                self.battery[path] = int(pct)
        self.schedule_rebuild()

    def _on_interfaces_removed(self, _conn, _sender, _path, _iface, _signal,
                               params, _data=None) -> None:
        path, interfaces = params.unpack()
        if DEVICE_IFACE in interfaces:
            self.devices.pop(path, None)
            self.battery.pop(path, None)
            self.busy.pop(path, None)
            self.fail.pop(path, None)
        self.schedule_rebuild()

    # --------------------------------------------------------------- adapter

    @property
    def _visible(self) -> bool:
        return self.window is not None and self.window.get_visible()

    def set_powered(self, on: bool) -> None:
        if self.bus is None or self.adapter_path is None or self._power_busy:
            return
        self._power_busy = True
        self.schedule_rebuild()

        def done(conn, result) -> None:
            self._power_busy = False
            try:
                conn.call_finish(result)
            except GLib.Error:
                # Reflect reality: the switch snaps back on the next rebuild.
                pass
            self.schedule_rebuild()

        self.bus.call(
            BUS_NAME, self.adapter_path, PROPS_IFACE, "Set",
            GLib.Variant(
                "(ssv)", (ADAPTER_IFACE, "Powered", GLib.Variant("b", on))
            ),
            None, Gio.DBusCallFlags.NONE, 15_000, None, done,
        )

    def start_discovery(self) -> None:
        if self.bus is None or self.adapter_path is None:
            return
        if not self.adapter.get("Powered") or self.adapter.get("Discovering"):
            return

        def done(conn, result) -> None:
            try:
                conn.call_finish(result)
            except GLib.Error as exc:
                if "InProgress" not in exc.message:
                    self._discovery_on = False
            self.schedule_rebuild()

        self._discovery_on = True
        self.bus.call(
            BUS_NAME, self.adapter_path, ADAPTER_IFACE, "StartDiscovery",
            None, None, Gio.DBusCallFlags.NONE, 10_000, None, done,
        )

    def _stop_discovery(self) -> None:
        self._want_discovery = False
        self._discovery_on = False
        if self.bus is None or self.adapter_path is None:
            return
        if not self.adapter.get("Discovering"):
            return
        self.bus.call(
            BUS_NAME, self.adapter_path, ADAPTER_IFACE, "StopDiscovery",
            None, None, Gio.DBusCallFlags.NONE, 5_000, None,
            lambda c, r: self._ignore_result(c, r),
        )

    def stop_discovery(self) -> None:
        self._stop_discovery()

    @staticmethod
    def _ignore_result(conn, result) -> None:
        try:
            conn.call_finish(result)
        except GLib.Error:
            pass

    def restart_discovery(self) -> None:
        if self.adapter.get("Powered"):
            self._want_discovery = True
            if self.adapter.get("Discovering"):
                self._stop_discovery()
            GLib.timeout_add(400, self._restart_later)

    def _restart_later(self) -> bool:
        self._want_discovery = True
        self.start_discovery()
        return False

    # --------------------------------------------------------- device actions

    def activate_device(self, path: str) -> None:
        props = self.devices.get(path)
        if not props or path in self.busy:
            return
        if props.get("Connected"):
            self.disconnect_device(path)
        elif props.get("Paired"):
            self.connect_device(path)
        else:
            # Trusted but unpaired (e.g. the bond was lost) must be re-paired,
            # otherwise Connect fails with "not paired".
            self.pair_device(path)

    def connect_device(self, path: str) -> None:
        self.busy[path] = "connect"
        self.fail.pop(path, None)
        self.schedule_rebuild()
        self._call_device(path, "Connect", self._after_connect)

    def disconnect_device(self, path: str) -> None:
        self.busy[path] = "disconnect"
        self.fail.pop(path, None)
        self.schedule_rebuild()
        self._call_device(path, "Disconnect", self._after_disconnect)

    def _call_device(self, path: str, method: str,
                     finished: Callable[[str, Optional[str]], None]) -> None:
        if self.bus is None:
            return

        def done(conn, result) -> None:
            error = None
            try:
                conn.call_finish(result)
            except GLib.Error as exc:
                error = exc.message
            finished(path, error)

        self.bus.call(
            BUS_NAME, path, DEVICE_IFACE, method,
            None, None, Gio.DBusCallFlags.NONE, DBUS_TIMEOUT, None, done,
        )

    def _after_connect(self, path: str, error: Optional[str]) -> None:
        props = self.devices.get(path, {})
        if error and not props.get("Paired"):
            # Some devices need a real pairing step before they will connect.
            self.pair_device(path)
            return

        self.busy.pop(path, None)
        if error:
            self.set_fail(path, "Couldn't connect")
        else:
            self.fail.pop(path, None)
            if is_audio(props):
                self._apply_sink(props.get("Address", ""), 8)
        self.schedule_rebuild()

    def _after_disconnect(self, path: str, error: Optional[str]) -> None:
        self.busy.pop(path, None)
        if error:
            self.set_fail(path, "Couldn't disconnect")
        else:
            self.fail.pop(path, None)
            if is_audio(self.devices.get(path, {})):
                self._restore_sink(self.devices.get(path, {}).get("Address", ""))
        self.schedule_rebuild()

    def pair_device(self, path: str) -> None:
        props = self.devices.get(path, {})
        mac = props.get("Address")
        if not mac:
            return

        self.busy[path] = "pair"
        self.fail.pop(path, None)
        self.schedule_rebuild()

        self.spawn(
            ["bluetoothctl", "--agent", "NoInputNoOutput",
             "--timeout", "25", "pair", mac],
            lambda _ok: self._after_pair(path, mac),
        )

    def _after_pair(self, path: str, mac: str) -> None:
        props = self.devices.get(path, {})
        if not (props.get("Paired") or props.get("Trusted")):
            # Give BlueZ a moment to publish the new Paired property.
            GLib.timeout_add(400, self._after_pair_check, path, mac)
            return
        self._set_trusted(path, lambda: self.connect_device(path))

    def _after_pair_check(self, path: str, mac: str) -> bool:
        props = self.devices.get(path, {})
        if props.get("Paired") or props.get("Trusted"):
            self._set_trusted(path, lambda: self.connect_device(path))
        else:
            self.busy.pop(path, None)
            self.set_fail(path, "Pairing failed")
            self.schedule_rebuild()
        return False

    def _set_trusted(self, path: str, then: Callable[[], None]) -> None:
        if self.bus is None:
            then()
            return

        def done(conn, result) -> None:
            try:
                conn.call_finish(result)
            except GLib.Error:
                pass
            then()

        self.bus.call(
            BUS_NAME, path, PROPS_IFACE, "Set",
            GLib.Variant(
                "(ssv)", (DEVICE_IFACE, "Trusted", GLib.Variant("b", True))
            ),
            None, Gio.DBusCallFlags.NONE, 8_000, None, done,
        )

    def set_fail(self, path: str, message: str) -> None:
        self.fail[path] = message
        self.schedule_rebuild()
        GLib.timeout_add_seconds(4, self._clear_fail, path, message)

    def _clear_fail(self, path: str, message: str) -> bool:
        if self.fail.get(path) == message:
            self.fail.pop(path, None)
            self.schedule_rebuild()
        return False

    # ------------------------------------------------------- subprocess utils

    @staticmethod
    def spawn(argv: list[str], done: Callable[[bool], None]) -> None:
        try:
            proc = Gio.Subprocess.new(
                argv,
                Gio.SubprocessFlags.STDOUT_SILENCE
                | Gio.SubprocessFlags.STDERR_SILENCE,
            )
        except GLib.Error:
            GLib.idle_add(done, False)
            return

        def finished(p, result) -> None:
            try:
                p.wait_check_finish(result)
                ok = True
            except GLib.Error:
                ok = False
            done(ok)

        proc.wait_check_async(None, finished)

    @staticmethod
    def spawn_capture(argv: list[str], done: Callable[[str], None]) -> None:
        try:
            proc = Gio.Subprocess.new(
                argv,
                Gio.SubprocessFlags.STDOUT_PIPE
                | Gio.SubprocessFlags.STDERR_SILENCE,
            )
        except GLib.Error:
            done("")
            return

        def finished(p, result) -> None:
            try:
                _ok, out, _err = p.communicate_utf8_finish(result)
            except GLib.Error:
                out = ""
            done(out or "")

        proc.communicate_utf8_async(None, None, finished)

    # ------------------------------------------------------------- audio sink

    def _apply_sink(self, mac: str, attempts: int) -> None:
        if not mac:
            return
        prefix = "bluez_output." + mac.replace(":", "_")

        def check(out: str) -> None:
            for line in out.splitlines():
                fields = line.split()
                if len(fields) > 1 and fields[1].startswith(prefix):
                    self.spawn(["pactl", "set-default-sink", fields[1]],
                               lambda _ok: None)
                    return
            if attempts > 1:
                GLib.timeout_add(350, self._apply_sink, mac, attempts - 1)

        GLib.timeout_add(300, self._sink_probe, prefix, check)

    def _sink_probe(self, _prefix: str, check: Callable[[str], None]) -> bool:
        self.spawn_capture(["pactl", "list", "short", "sinks"], check)
        return False

    def _restore_sink(self, mac: str) -> None:
        if not mac:
            return
        prefix = "bluez_output." + mac.replace(":", "_")

        def got_default(current: str) -> None:
            if not current.strip().startswith(prefix):
                return

            def got_sinks(out: str) -> None:
                for line in out.splitlines():
                    fields = line.split()
                    if len(fields) > 1 and not fields[1].startswith("bluez_"):
                        self.spawn(["pactl", "set-default-sink", fields[1]],
                                   lambda _ok: None)
                        return

            self.spawn_capture(["pactl", "list", "short", "sinks"], got_sinks)

        self.spawn_capture(["pactl", "get-default-sink"], got_default)

    # ---------------------------------------------------------------- window

    def do_activate(self) -> None:  # noqa: N802 (GObject naming)
        log("activate; window=", self.window, "visible=",
            bool(self.window and self.window.get_visible()))
        if self.window is not None and self.window.get_visible():
            self.close_panel()
            return

        if self.window is None and self._recently_closed():
            # A second click arrived right after the panel closed; don't bounce
            # it back open.
            self.quit()
            return

        self._build_window()

    @staticmethod
    def _recently_closed() -> bool:
        try:
            return time.time() - os.stat(CLOSE_STAMP).st_mtime < 0.45
        except OSError:
            return False

    @staticmethod
    def _mark_closed() -> None:
        try:
            with open(CLOSE_STAMP, "w", encoding="utf-8"):
                pass
        except OSError:
            pass

    def _build_window(self) -> None:
        log("building window")
        self._closing = False
        self._dbus_error = None
        self._want_discovery = True

        self.backdrop = self._build_backdrop()
        if self.backdrop is not None:
            self.add_window(self.backdrop)
            self.backdrop.show_all()

        win = Gtk.Window()
        win.set_name("bt-window")
        win.set_decorated(False)
        win.set_resizable(False)
        win.set_skip_taskbar_hint(True)
        win.set_skip_pager_hint(True)
        win.set_type_hint(Gdk.WindowTypeHint.UTILITY)
        win.set_size_request(PANEL_WIDTH + 20, -1)
        win.get_style_context().add_class("bt-window")

        visual = win.get_screen().get_rgba_visual()
        if visual is not None:
            win.set_visual(visual)
        win.set_app_paintable(True)

        GtkLayerShell.init_for_window(win)
        GtkLayerShell.set_namespace(win, "bluetooth-panel")
        GtkLayerShell.set_layer(win, GtkLayerShell.Layer.OVERLAY)
        GtkLayerShell.set_anchor(win, GtkLayerShell.Edge.TOP, True)
        GtkLayerShell.set_anchor(win, GtkLayerShell.Edge.RIGHT, True)
        GtkLayerShell.set_margin(win, GtkLayerShell.Edge.TOP, 38)
        GtkLayerShell.set_margin(win, GtkLayerShell.Edge.RIGHT, 8)
        GtkLayerShell.set_exclusive_zone(win, 0)
        GtkLayerShell.set_keyboard_mode(
            win, GtkLayerShell.KeyboardMode.ON_DEMAND
        )

        root = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        card.get_style_context().add_class("bt-card")
        root.pack_start(card, True, True, 0)
        win.add(root)

        card.pack_start(self._build_header(), False, False, 0)

        self.body = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        self.scroll = Gtk.ScrolledWindow()
        self.scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        self.scroll.set_overlay_scrolling(True)
        self.scroll.set_propagate_natural_height(True)
        self.scroll.set_max_content_height(MAX_LIST_HEIGHT)
        self.scroll.add(self.body)
        card.pack_start(self.scroll, True, True, 0)

        self.window = win
        self.add_window(win)
        win.connect("delete-event", self._on_delete)
        win.connect("key-press-event", self._on_key)

        self.rebuild()
        win.show_all()
        log("window shown; adapter=", self.adapter_path, "powered=", self.adapter.get("Powered"))

        if self.adapter.get("Powered"):
            self.start_discovery()
        self.schedule_rebuild()

    def _build_backdrop(self) -> Optional[Gtk.Window]:
        """Full-screen transparent surface so tapping outside closes the panel.

        A layer-shell popover does not reliably receive focus-out events on
        every compositor, so a click-catcher is the dependable way to dismiss
        it (and it behaves like the iPhone popover: the outside tap is eaten).
        """
        backdrop = Gtk.Window()
        backdrop.set_name("bt-backdrop")
        backdrop.set_decorated(False)
        backdrop.set_resizable(False)
        backdrop.set_skip_taskbar_hint(True)
        backdrop.set_skip_pager_hint(True)
        backdrop.set_type_hint(Gdk.WindowTypeHint.UTILITY)
        backdrop.get_style_context().add_class("bt-backdrop")

        visual = backdrop.get_screen().get_rgba_visual()
        if visual is not None:
            backdrop.set_visual(visual)
        backdrop.set_app_paintable(True)

        GtkLayerShell.init_for_window(backdrop)
        GtkLayerShell.set_namespace(backdrop, "bluetooth-panel-backdrop")
        GtkLayerShell.set_layer(backdrop, GtkLayerShell.Layer.TOP)
        for edge in (GtkLayerShell.Edge.TOP, GtkLayerShell.Edge.BOTTOM,
                     GtkLayerShell.Edge.LEFT, GtkLayerShell.Edge.RIGHT):
            GtkLayerShell.set_anchor(backdrop, edge, True)
        GtkLayerShell.set_exclusive_zone(backdrop, 0)
        GtkLayerShell.set_keyboard_mode(backdrop, GtkLayerShell.KeyboardMode.NONE)

        catcher = Gtk.EventBox()
        catcher.get_style_context().add_class("bt-backdrop-box")
        catcher.add_events(Gdk.EventMask.BUTTON_PRESS_MASK)
        catcher.connect("button-press-event", self._on_backdrop_press)
        backdrop.add(catcher)
        return backdrop

    def _on_backdrop_press(self, *_args) -> bool:
        self.close_panel()
        return True

    def _build_header(self) -> Gtk.Box:
        header = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        header.set_margin_bottom(12)

        titles = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        titles.set_valign(Gtk.Align.CENTER)

        title = Gtk.Label(label="Bluetooth")
        title.set_xalign(0)
        title.get_style_context().add_class("bt-title")

        hostname = GLib.get_host_name() or "Bluetooth"
        subtitle = Gtk.Label(label=hostname)
        subtitle.set_xalign(0)
        subtitle.get_style_context().add_class("bt-subtitle")

        titles.pack_start(title, False, False, 0)
        titles.pack_start(subtitle, False, False, 0)
        header.pack_start(titles, True, True, 0)

        self.power_switch = Gtk.Switch()
        self.power_switch.set_valign(Gtk.Align.CENTER)
        self.power_switch.set_tooltip_text("Turn Bluetooth on or off")
        self.power_switch.connect("notify::active", self._on_switch_changed)
        header.pack_start(self.power_switch, False, False, 0)

        close = Gtk.Button()
        close.set_relief(Gtk.ReliefStyle.NONE)
        close.get_style_context().add_class("bt-close")
        close.set_tooltip_text("Close (Esc)")
        close.add(Gtk.Image.new_from_icon_name(
            "window-close-symbolic", Gtk.IconSize.BUTTON))
        close.connect("clicked", lambda _b: self.close_panel())
        header.pack_start(close, False, False, 0)

        return header

    def _on_switch_changed(self, switch: Gtk.Switch, _pspec) -> None:
        if self._sync_switch:
            return
        self.set_powered(switch.get_active())

    # ---------------------------------------------------------------- rebuild

    def schedule_rebuild(self) -> None:
        if self._rebuild_pending or self.body is None:
            return
        self._rebuild_pending = True
        GLib.timeout_add(60, self._rebuild_now)

    def _rebuild_now(self) -> bool:
        self._rebuild_pending = False
        self.rebuild()
        return False

    def rebuild(self) -> None:
        if self.body is None or self.window is None:
            return

        scroll_to = 0.0
        if self.scroll is not None and self.body.get_children():
            adjustment = self.scroll.get_vadjustment()
            if adjustment is not None:
                scroll_to = adjustment.get_value()

        for child in self.body.get_children():
            self.body.remove(child)

        powered = bool(self.adapter.get("Powered"))
        if self.power_switch is not None:
            self._sync_switch = True
            self.power_switch.set_active(powered)
            self._sync_switch = False
            self.power_switch.set_sensitive(
                self.adapter_path is not None and not self._power_busy
            )

        if self._dbus_error:
            self.body.pack_start(
                self._message_view("dialog-error-symbolic", "Bluetooth unavailable",
                                   self._dbus_error),
                True, True, 0,
            )
        elif self.adapter_path is None:
            self.body.pack_start(
                self._message_view("bluetooth-symbolic", "No Bluetooth adapter",
                                   "No controller was found."),
                True, True, 0,
            )
        elif not powered:
            text = ("Turning Bluetooth on…" if self._power_busy else
                    "Turn it on to see nearby devices.")
            self.body.pack_start(
                self._message_view("bluetooth-symbolic", "Bluetooth is off", text),
                True, True, 0,
            )
        else:
            my_devices, nearby = self._device_groups()
            if my_devices:
                self.body.pack_start(
                    self._section("My Devices", my_devices, spinner=False),
                    False, False, 0,
                )
            if nearby:
                self.body.pack_start(
                    self._section("Nearby Devices", nearby, spinner=True),
                    False, False, 0,
                )
            if not my_devices and not nearby:
                self.body.pack_start(
                    self._searching_view(), False, False, 0
                )
            self.body.pack_start(self._footer(), False, False, 0)

        self.body.show_all()

        if scroll_to and self.scroll is not None:
            adjustment = self.scroll.get_vadjustment()
            if adjustment is not None:
                GLib.idle_add(adjustment.set_value, scroll_to)

    def _device_groups(self) -> tuple[list[str], list[str]]:
        mine: list[str] = []
        nearby: list[str] = []

        for path, props in self.devices.items():
            adapter = props.get("Adapter")
            if adapter and adapter != self.adapter_path:
                continue
            if not (props.get("Name") or props.get("Alias")):
                continue

            connected = bool(props.get("Connected"))
            paired = bool(props.get("Paired")) or bool(props.get("Trusted"))
            if connected or paired:
                mine.append(path)
            else:
                nearby.append(path)

        def my_key(path: str):
            props = self.devices[path]
            return (
                not bool(props.get("Connected")),
                device_name(props).lower(),
            )

        def nearby_key(path: str):
            props = self.devices[path]
            rssi = props.get("RSSI")
            if not isinstance(rssi, int):
                rssi = -999
            return (-rssi, device_name(props).lower())

        mine.sort(key=my_key)
        nearby.sort(key=nearby_key)
        return mine, nearby

    # ----------------------------------------------------------------- widgets

    def _section(self, title: str, paths: list[str],
                 spinner: bool) -> Gtk.Box:
        section = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)

        header = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        header.set_margin_top(12 if title != "My Devices" else 0)
        header.set_margin_bottom(6)
        header.set_margin_start(6)
        header.set_margin_end(6)

        label = Gtk.Label(label=title.upper())
        label.set_xalign(0)
        label.get_style_context().add_class("bt-section")
        header.pack_start(label, True, True, 0)

        if spinner:
            spin = Gtk.Spinner()
            spin.set_size_request(14, 14)
            spin.get_style_context().add_class("bt-spinner")
            spin.start()
            header.pack_end(spin, False, False, 0)

        section.pack_start(header, False, False, 0)

        group = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        group.get_style_context().add_class("bt-group")
        for index, path in enumerate(paths):
            group.pack_start(self._device_row(path), False, False, 0)
            if index != len(paths) - 1:
                line = Gtk.Box()
                line.set_size_request(-1, 1)
                line.get_style_context().add_class("bt-line")
                group.pack_start(line, False, False, 0)

        section.pack_start(group, False, False, 0)
        return section

    def _device_row(self, path: str) -> Gtk.Button:
        props = self.devices.get(path, {})
        connected = bool(props.get("Connected"))

        button = Gtk.Button()
        button.set_relief(Gtk.ReliefStyle.NONE)
        button.get_style_context().add_class("bt-row")
        button.set_tooltip_text(
            f"{device_name(props)}\n{props.get('Address', '')}"
        )
        button.connect("clicked", lambda _b, p=path: self.activate_device(p))

        row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        button.add(row)

        icon_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        icon_box.set_size_request(40, 40)
        icon_box.get_style_context().add_class("bt-icon")
        icon = Gtk.Image.new_from_icon_name(icon_for(props), Gtk.IconSize.DND)
        icon.set_pixel_size(20)
        icon.set_halign(Gtk.Align.CENTER)
        icon.set_valign(Gtk.Align.CENTER)
        icon_box.pack_start(icon, True, True, 0)
        row.pack_start(icon_box, False, False, 0)

        text = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=1)
        text.set_valign(Gtk.Align.CENTER)

        name = Gtk.Label(label=device_name(props))
        name.set_xalign(0)
        name.set_ellipsize(Pango.EllipsizeMode.END)
        name.set_max_width_chars(24)
        name.get_style_context().add_class("bt-name")

        status, kind = self._status(path, props, connected)
        sub = Gtk.Label(label=status)
        sub.set_xalign(0)
        sub.set_ellipsize(Pango.EllipsizeMode.END)
        sub.get_style_context().add_class("bt-sub")
        if kind:
            sub.get_style_context().add_class(kind)

        text.pack_start(name, False, False, 0)
        text.pack_start(sub, False, False, 0)
        row.pack_start(text, True, True, 0)

        accessory = self._accessory(path, props, connected)
        if accessory is not None:
            row.pack_end(accessory, False, False, 0)

        return button

    def _status(self, path: str, props: dict, connected: bool) -> tuple[str, str]:
        if path in self.fail:
            return self.fail[path], "bt-err"
        action = self.busy.get(path)
        if action == "connect":
            return "Connecting…", ""
        if action == "pair":
            return "Pairing…", ""
        if action == "disconnect":
            return "Disconnecting…", ""
        if connected:
            return "Connected", "bt-ok"
        if props.get("Paired") or props.get("Trusted"):
            return "Not Connected", ""
        return "Available", ""

    def _accessory(self, path: str, props: dict,
                   connected: bool) -> Optional[Gtk.Widget]:
        if path in self.busy:
            spin = Gtk.Spinner()
            spin.set_size_request(18, 18)
            spin.get_style_context().add_class("bt-spinner")
            spin.start()
            return spin

        if connected:
            pct = self.battery.get(path)
            if pct is not None:
                box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=4)
                box.set_valign(Gtk.Align.CENTER)
                batt = Gtk.Image.new_from_icon_name(
                    "battery-symbolic", Gtk.IconSize.MENU)
                batt.get_style_context().add_class("bt-batt")
                label = Gtk.Label(label=f"{int(pct)}%")
                label.get_style_context().add_class("bt-batt")
                box.pack_start(batt, False, False, 0)
                box.pack_start(label, False, False, 0)
                return box

            check = Gtk.Image.new_from_icon_name(
                "object-select-symbolic", Gtk.IconSize.MENU)
            check.get_style_context().add_class("bt-check")
            return check

        return None

    def _message_view(self, icon_name: str, title: str,
                      text: str) -> Gtk.Box:
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        box.set_valign(Gtk.Align.CENTER)
        box.set_halign(Gtk.Align.CENTER)
        box.set_margin_top(22)
        box.set_margin_bottom(18)

        icon = Gtk.Image.new_from_icon_name(icon_name, Gtk.IconSize.DIALOG)
        icon.set_pixel_size(42)
        icon.get_style_context().add_class("bt-off-icon")

        title_label = Gtk.Label(label=title)
        title_label.get_style_context().add_class("bt-off-title")

        text_label = Gtk.Label(label=text)
        text_label.set_line_wrap(True)
        text_label.set_justify(Gtk.Justification.CENTER)
        text_label.set_max_width_chars(34)
        text_label.get_style_context().add_class("bt-off-text")

        box.pack_start(icon, False, False, 0)
        box.pack_start(title_label, False, False, 0)
        box.pack_start(text_label, False, False, 0)
        return box

    def _searching_view(self) -> Gtk.Box:
        box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        box.set_halign(Gtk.Align.CENTER)
        box.set_margin_top(22)
        box.set_margin_bottom(22)

        spin = Gtk.Spinner()
        spin.set_size_request(18, 18)
        spin.get_style_context().add_class("bt-spinner")
        spin.start()

        label = Gtk.Label(label="Searching for nearby devices…")
        label.get_style_context().add_class("bt-off-text")

        box.pack_start(spin, False, False, 0)
        box.pack_start(label, False, False, 0)
        return box

    def _footer(self) -> Gtk.Box:
        footer = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        footer.set_margin_top(8)
        footer.set_margin_start(4)
        footer.set_margin_end(2)

        hint = Gtk.Label(label="Nearby devices appear as they're found")
        hint.set_xalign(0)
        hint.set_ellipsize(Pango.EllipsizeMode.END)
        hint.get_style_context().add_class("bt-off-text")
        footer.pack_start(hint, True, True, 0)

        rescan = Gtk.Button(label="Rescan")
        rescan.set_relief(Gtk.ReliefStyle.NONE)
        rescan.get_style_context().add_class("bt-link")
        rescan.connect("clicked", lambda _b: self.restart_discovery())
        footer.pack_end(rescan, False, False, 0)

        return footer

    # ------------------------------------------------------------------ close

    def close_panel(self) -> None:
        log("close_panel; closing=", self._closing)
        if self._closing:
            return
        self._closing = True
        self._stop_discovery()
        self._mark_closed()
        if self.window is not None:
            self.window.hide()
        if self.backdrop is not None:
            self.backdrop.hide()
        self.quit()

    def _on_delete(self, *_args) -> bool:
        self.close_panel()
        return True

    def _on_key(self, _widget, event) -> bool:
        if event.keyval == Gdk.KEY_Escape:
            self.close_panel()
            return True
        return False

    def _on_signal(self) -> bool:
        self.close_panel()
        return False


# ---------------------------------------------------------------- dump mode

def dump() -> int:
    try:
        bus = Gio.bus_get_sync(Gio.BusType.SYSTEM, None)
        reply = bus.call_sync(
            BUS_NAME, "/", OM_IFACE, "GetManagedObjects",
            None, None, Gio.DBusCallFlags.NONE, 8_000, None,
        )
    except GLib.Error as exc:
        print(f"error: {exc.message}", file=sys.stderr)
        return 1

    data = reply.unpack()
    if isinstance(data, tuple):
        data = data[0]

    adapter_path = None
    adapter: dict = {}
    devices: list[tuple[str, dict, Optional[int]]] = []

    for path, interfaces in data.items():
        if ADAPTER_IFACE in interfaces:
            adapter_path = path
            adapter = unpack_props(interfaces[ADAPTER_IFACE])
        if DEVICE_IFACE in interfaces:
            props = unpack_props(interfaces[DEVICE_IFACE])
            pct = None
            if BATTERY_IFACE in interfaces:
                value = interfaces[BATTERY_IFACE].get("Percentage")
                if value is not None:
                    pct = int(value)
            devices.append((path, props, pct))

    if adapter_path is None:
        print("adapter: none")
        return 0

    print(
        f"adapter: {adapter.get('Alias')} "
        f"({adapter.get('Address')}) powered={adapter.get('Powered')} "
        f"discovering={adapter.get('Discovering')}"
    )
    if not devices:
        print("devices: none")
        return 0

    devices.sort(key=lambda item: (
        not bool(item[1].get("Paired") or item[1].get("Trusted")),
        device_name(item[1]).lower(),
    ))
    print(f"devices ({len(devices)}):")
    for _path, props, pct in devices:
        state = []
        state.append("connected" if props.get("Connected") else "not-connected")
        state.append("paired" if props.get("Paired") else "unpaired")
        if props.get("Trusted"):
            state.append("trusted")
        if pct is not None:
            state.append(f"battery={int(pct)}%")
        print(
            f"  {props.get('Address', '?')}  {device_name(props):<26}  "
            f"{' '.join(state)}"
        )
    return 0


def main() -> int:
    if "--help" in sys.argv or "-h" in sys.argv:
        print(__doc__)
        return 0
    if "--dump" in sys.argv:
        return dump()

    # Match the dark/purple Waybar aesthetic.
    settings = Gtk.Settings.get_default()
    if settings is not None:
        settings.set_property("gtk-application-prefer-dark-theme", True)

    app = BluetoothApp()
    return app.run([sys.argv[0]])


if __name__ == "__main__":
    raise SystemExit(main())
