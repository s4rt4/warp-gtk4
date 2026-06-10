#!/usr/bin/env python3
"""
warp-gtk4 — A minimal native GTK4/libadwaita GUI for the Cloudflare WARP CLI.

Built for systems where the official WARP GUI is unusable (e.g. Fedora 43,
which dropped webkit2gtk3). It drives the headless `warp-cli` binary that talks
to the running `warp-svc` daemon — no WebKit required.

Scope: only features available to free / consumer WARP accounts are exposed.
Zero Trust / Teams, MDM, WARP Connector, split tunnel, virtual networks and
compliance-environment controls are intentionally left to warp-cli.
"""

import json
import os
import shutil
import subprocess
import threading

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
gi.require_version("GdkPixbuf", "2.0")
from gi.repository import Adw, Gdk, GdkPixbuf, Gio, GLib, Gtk  # noqa: E402

WARP_CLI = shutil.which("warp-cli") or "/usr/bin/warp-cli"
POLL_INTERVAL_SECONDS = 2
APP_ID = "dev.local.warp_gtk4"

# Status artwork is loaded at runtime from the official WARP package if it is
# present, otherwise from a local assets/ dir (useful when running from source),
# and otherwise we fall back to stock symbolic icons. Cloudflare's artwork is
# intentionally NOT bundled/redistributed with this project.
ASSET_DIRS = [
    "/usr/lib/warp/data/flutter_assets/assets/svgs",
    os.path.join(os.path.dirname(os.path.abspath(__file__)), "assets"),
]

# The official WARP app icon ships with cloudflare-warp; we reference it on disk
# (never bundle it) for the window/About icon, falling back to our own icon name.
OFFICIAL_APP_ICON_DIR = "/usr/lib/warp/data/flutter_assets/assets/app_icon/pngs"
OFFICIAL_APP_ICON_NAME = "cloudflare-one-client-logo"


def app_icon_name():
    """Prefer the official WARP app icon if installed, else our own."""
    if os.path.exists(os.path.join(
            OFFICIAL_APP_ICON_DIR, OFFICIAL_APP_ICON_NAME + ".png")):
        return OFFICIAL_APP_ICON_NAME
    return "warp-gtk4"


STATUS_ICONS = {
    "Connected": "cloud-connected.svg",
    "Connecting": "cloud-connecting.svg",
    "Disconnecting": "cloud-connecting.svg",
    "Disconnected": "cloud-disconnected.svg",
}
_DEFAULT_STATUS_ICON = "cloud-disconnected.svg"

_texture_cache = {}


def _find_asset(filename):
    """Return the first existing path for an asset across ASSET_DIRS, or None."""
    for directory in ASSET_DIRS:
        path = os.path.join(directory, filename)
        if os.path.exists(path):
            return path
    return None


def status_texture(status, size=180):
    """Return a cached Gdk.Texture for a status name, rendered from the SVG."""
    filename = STATUS_ICONS.get(status, _DEFAULT_STATUS_ICON)
    key = (filename, size)
    if key not in _texture_cache:
        path = _find_asset(filename)
        if path is None:
            _texture_cache[key] = None
        else:
            try:
                pixbuf = GdkPixbuf.Pixbuf.new_from_file_at_size(path, size, size)
                # Render to PNG bytes, then build the texture from those — the
                # older Gdk.Texture.new_for_pixbuf() is deprecated since GTK 4.20.
                _ok, png = pixbuf.save_to_bufferv("png", [], [])
                _texture_cache[key] = Gdk.Texture.new_from_bytes(
                    GLib.Bytes.new(png))
            except GLib.Error:
                _texture_cache[key] = None
    return _texture_cache[key]

# Operating modes exposed by `warp-cli mode`. (value, human label)
MODES = [
    ("warp", "WARP (tunnel + DNS)"),
    ("doh", "DoH only (no tunnel)"),
    ("warp+doh", "WARP + DoH"),
    ("dot", "DoT only (no tunnel)"),
    ("warp+dot", "WARP + DoT"),
    ("proxy", "Proxy (SOCKS5)"),
    ("tunnel_only", "Tunnel only (no DNS proxy)"),
]

# `dns families` modes (Consumer only). (value, human label)
FAMILIES = [
    ("off", "Off"),
    ("malware", "Block malware"),
    ("full", "Block malware + adult content"),
]

# `tunnel protocol set` values (Consumer only). (value, human label)
PROTOCOLS = [
    ("MASQUE", "MASQUE (HTTP/3, default)"),
    ("WireGuard", "WireGuard (legacy)"),
]


def run_warp(*args, timeout=15):
    """Run warp-cli synchronously. Returns (ok: bool, stdout: str, stderr: str)."""
    try:
        proc = subprocess.run(
            [WARP_CLI, *args],
            capture_output=True,
            text=True,
            timeout=timeout,
        )
        return proc.returncode == 0, proc.stdout.strip(), proc.stderr.strip()
    except subprocess.TimeoutExpired:
        return False, "", "Command timed out"
    except FileNotFoundError:
        return False, "", f"warp-cli not found at {WARP_CLI}"


def run_async(args, on_done=None):
    """Run warp-cli in a background thread; deliver result on the GTK main loop."""
    def worker():
        result = run_warp(*args)
        if on_done is not None:
            GLib.idle_add(on_done, *result)

    threading.Thread(target=worker, daemon=True).start()


class WarpWindow(Adw.ApplicationWindow):
    def __init__(self, app):
        super().__init__(application=app, title="Cloudflare WARP")
        self.set_default_size(420, 560)
        self._busy = False  # guards against overlapping connect/disconnect
        self._current_mode = None
        self._current_protocol = None
        self._install_css()
        self._install_icons()

        # ---- Layout scaffolding -------------------------------------------
        toolbar = Adw.ToolbarView()
        header = Adw.HeaderBar()

        refresh_btn = Gtk.Button(icon_name="view-refresh-symbolic")
        refresh_btn.set_tooltip_text("Refresh status now")
        refresh_btn.connect("clicked", lambda _b: self.refresh_status())
        header.pack_start(refresh_btn)

        menu = Gio.Menu()
        theme_menu = Gio.Menu()
        theme_menu.append("Follow system", "app.theme::system")
        theme_menu.append("Light", "app.theme::light")
        theme_menu.append("Dark", "app.theme::dark")
        menu.append_submenu("Theme", theme_menu)
        menu.append("About", "app.about")
        menu_btn = Gtk.MenuButton(icon_name="open-menu-symbolic", menu_model=menu)
        header.pack_end(menu_btn)

        # GNOME has no system tray, so offer an explicit minimize button: the
        # window drops to the dock/overview while warp-svc polling keeps running.
        min_btn = Gtk.Button(icon_name="window-minimize-symbolic")
        min_btn.set_tooltip_text("Minimize (keeps running in the background)")
        min_btn.connect("clicked", lambda _b: self.minimize())
        header.pack_end(min_btn)

        toolbar.add_top_bar(header)

        # Toast overlay for transient feedback (errors, actions).
        self.toasts = Adw.ToastOverlay()

        page = Adw.PreferencesPage()
        self.toasts.set_child(page)
        toolbar.set_content(self.toasts)
        self.set_content(toolbar)

        # ---- Status hero ---------------------------------------------------
        status_group = Adw.PreferencesGroup()
        hero = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        hero.set_halign(Gtk.Align.CENTER)
        hero.set_margin_top(18)
        hero.set_margin_bottom(18)

        self.status_image = Gtk.Image()
        self.status_image.set_pixel_size(96)
        self.status_image.set_halign(Gtk.Align.CENTER)

        self.status_title = Gtk.Label(label="Checking…")
        self.status_title.add_css_class("title-1")

        self.status_subtitle = Gtk.Label(label=" ")
        self.status_subtitle.add_css_class("dim-label")
        self.status_subtitle.set_wrap(True)
        self.status_subtitle.set_justify(Gtk.Justification.CENTER)

        hero.append(self.status_image)
        hero.append(self.status_title)
        hero.append(self.status_subtitle)
        self._set_status_icon("Disconnected")
        status_group.add(hero)
        page.add(status_group)

        # ---- Minimal-mode connect toggle (big, centered) ------------------
        self.minimal_group = Adw.PreferencesGroup()
        minimal_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        minimal_box.set_halign(Gtk.Align.CENTER)
        minimal_box.set_margin_top(4)
        minimal_box.set_margin_bottom(16)
        self.connect_switch_big = Gtk.Switch()
        self.connect_switch_big.add_css_class("big-switch")
        self.connect_switch_big.add_css_class("connect-switch")
        self.connect_switch_big.set_halign(Gtk.Align.CENTER)
        self.connect_switch_big.set_tooltip_text("Toggle the WARP tunnel")
        self._big_switch_handler = self.connect_switch_big.connect(
            "notify::active", self.on_switch_toggled
        )
        minimal_box.append(self.connect_switch_big)
        self.minimal_group.add(minimal_box)
        page.add(self.minimal_group)

        # ---- Advanced-mode toggle (visible in both modes) -----------------
        advanced_group = Adw.PreferencesGroup()
        self.advanced_row = Adw.SwitchRow(title="Advanced mode")
        self.advanced_row.set_subtitle("Show all settings and diagnostics")
        self.advanced_row.connect("notify::active", self.on_advanced_toggled)
        advanced_group.add(self.advanced_row)
        page.add(advanced_group)

        # ---- Controls ------------------------------------------------------
        controls = Adw.PreferencesGroup(title="Connection")

        self.connect_switch = Adw.SwitchRow(title="Disconnected")
        self.connect_switch.set_subtitle("Toggle the WARP tunnel")
        self.connect_switch.add_css_class("connect-switch")
        self._switch_handler = self.connect_switch.connect(
            "notify::active", self.on_switch_toggled
        )
        controls.add(self.connect_switch)

        self.mode_row = Adw.ComboRow(title="Mode")
        self.mode_row.set_subtitle("Operating mode")
        self.mode_row.set_model(self._string_list(MODES))
        self._mode_handler = self.mode_row.connect(
            "notify::selected", self.on_mode_changed
        )
        controls.add(self.mode_row)

        self.protocol_row = Adw.ComboRow(title="Tunnel protocol")
        self.protocol_row.set_subtitle("Transport used for the tunnel")
        self.protocol_row.set_model(self._string_list(PROTOCOLS))
        self._protocol_handler = self.protocol_row.connect(
            "notify::selected", self.on_protocol_changed
        )
        controls.add(self.protocol_row)
        page.add(controls)

        # ---- Privacy & DNS -------------------------------------------------
        privacy = Adw.PreferencesGroup(
            title="Privacy and DNS",
            description="Filtering and logging are applied via 1.1.1.1 DNS.",
        )

        self.families_row = Adw.ComboRow(title="Families Mode")
        self.families_row.set_subtitle("Block malware / adult content via DNS")
        self.families_row.set_model(self._string_list(FAMILIES))
        self._families_handler = self.families_row.connect(
            "notify::selected", self.on_families_changed
        )
        privacy.add(self.families_row)

        self.dns_log_row = Adw.SwitchRow(title="DNS query logging")
        self.dns_log_row.set_subtitle("Record DNS queries (visible via warp-cli -l)")
        self._dns_log_handler = self.dns_log_row.connect(
            "notify::active", self.on_dns_log_toggled
        )
        privacy.add(self.dns_log_row)
        page.add(privacy)

        # ---- Trusted networks ---------------------------------------------
        trusted = Adw.PreferencesGroup(
            title="Trusted Networks",
            description="Automatically turn WARP off on these network types.",
        )

        self.wifi_row = Adw.SwitchRow(title="Disable on Wi-Fi")
        self.wifi_row.set_subtitle("Turn WARP off on any Wi-Fi network")
        self._wifi_handler = self.wifi_row.connect(
            "notify::active", lambda *_a: self.on_trusted_toggled("wifi", self.wifi_row)
        )
        trusted.add(self.wifi_row)

        self.ethernet_row = Adw.SwitchRow(title="Disable on Ethernet")
        self.ethernet_row.set_subtitle("Turn WARP off on any wired network")
        self._ethernet_handler = self.ethernet_row.connect(
            "notify::active",
            lambda *_a: self.on_trusted_toggled("ethernet", self.ethernet_row),
        )
        trusted.add(self.ethernet_row)
        page.add(trusted)

        # ---- Details (account + diagnostics) ------------------------------
        details = Adw.PreferencesGroup(title="Details")

        self.account_row = Adw.ActionRow(title="Account")
        self.account_row.set_subtitle("—")
        self.account_row.add_suffix(self._copy_button("account"))
        details.add(self.account_row)

        self.device_row = Adw.ActionRow(title="Device ID")
        self.device_row.set_subtitle("—")
        details.add(self.device_row)

        # Read-only diagnostics, each opens a scrollable output dialog.
        details.add(self._action_row(
            "Statistics", "View", lambda: self._run_to_dialog(
                "Statistics", ["stats"], structured=True)))
        details.add(self._action_row(
            "Tunnel stats", "View", lambda: self._run_to_dialog(
                "Tunnel stats", ["tunnel", "stats"])))
        details.add(self._action_row(
            "DNS stats", "View", lambda: self._run_to_dialog(
                "DNS stats", ["dns", "stats"])))
        details.add(self._action_row(
            "Network info", "View", lambda: self._run_to_dialog(
                "Network info", ["debug", "network"])))
        details.add(self._action_row(
            "Devices on account", "View", lambda: self._run_to_dialog(
                "Devices", ["registration", "devices"])))
        details.add(self._action_row(
            "Account certificates", "View", lambda: self._run_to_dialog(
                "Certificates", ["certs"])))
        details.add(self._action_row(
            "Speed test", "Run", self.on_speed_test))
        page.add(details)

        # ---- Maintenance (account actions) --------------------------------
        maint = Adw.PreferencesGroup(
            title="Maintenance",
            description="Account and key management.",
        )
        maint.add(self._action_row(
            "Rotate tunnel keys", "Rotate", self.on_rotate_keys))
        maint.add(self._action_row(
            "Apply WARP+ license", "Apply…", self.on_apply_license))
        maint.add(self._action_row(
            "Reset settings to default", "Reset", self.on_reset_settings,
            destructive=True))
        maint.add(self._action_row(
            "Re-register this device", "Re-register", self.on_reregister,
            destructive=True))
        maint.add(self._action_row(
            "Delete registration", "Delete", self.on_delete_registration,
            destructive=True))
        page.add(maint)

        # Groups shown only in advanced mode; start collapsed (minimal mode).
        self._advanced_groups = [controls, privacy, trusted, details, maint]
        self._set_advanced(False)

        # ---- Kick off ------------------------------------------------------
        self.load_registration()
        self.load_settings()
        self.refresh_status()
        GLib.timeout_add_seconds(POLL_INTERVAL_SECONDS, self._poll_tick)

    def _install_icons(self):
        """Make the official WARP app icon resolvable by name (for the window
        and About dialog) by adding its on-disk directory to the icon theme."""
        display = Gdk.Display.get_default()
        if display is not None and os.path.isdir(OFFICIAL_APP_ICON_DIR):
            theme = Gtk.IconTheme.get_for_display(display)
            theme.add_search_path(OFFICIAL_APP_ICON_DIR)
        Gtk.Window.set_default_icon_name(app_icon_name())

    def _install_css(self):
        """Style the connect switches: big pill in minimal mode, and a
        blue-when-connected / orange-when-disconnected colour on both."""
        css = Gtk.CssProvider()
        data = (
            # Minimal-mode connect switch: large, fully pill-shaped.
            "switch.big-switch {"
            "  min-width: 96px; min-height: 48px; border-radius: 24px;"
            "}"
            "switch.big-switch > slider {"
            "  min-width: 40px; min-height: 40px; border-radius: 20px;"
            "}"
            # Connect toggles only: blue = connected, orange = disconnected.
            "switch.connect-switch:checked,"
            ".connect-switch switch:checked {"
            "  background-color: #3584e4; background-image: none;"
            "}"
            "switch.connect-switch:not(:checked),"
            ".connect-switch switch:not(:checked) {"
            "  background-color: #e66100; background-image: none;"
            "}"
        )
        if hasattr(css, "load_from_string"):
            css.load_from_string(data)
        else:
            css.load_from_data(data.encode())
        Gtk.StyleContext.add_provider_for_display(
            Gdk.Display.get_default(), css,
            Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION,
        )

    def on_advanced_toggled(self, switch, _param):
        self._set_advanced(switch.get_active())

    def _set_advanced(self, advanced):
        self.minimal_group.set_visible(not advanced)
        for group in self._advanced_groups:
            group.set_visible(advanced)

    # -- helpers ------------------------------------------------------------
    def _copy_button(self, kind):
        btn = Gtk.Button(icon_name="edit-copy-symbolic")
        btn.set_valign(Gtk.Align.CENTER)
        btn.add_css_class("flat")
        btn.set_tooltip_text("Copy")
        btn.connect("clicked", lambda _b: self._copy_row(kind))
        return btn

    def _copy_row(self, kind):
        row = self.account_row if kind == "account" else self.device_row
        text = row.get_subtitle() or ""
        self.get_clipboard().set(text)
        self.toast(f"Copied: {text}")

    def toast(self, message):
        self.toasts.add_toast(Adw.Toast(title=message, timeout=3))

    @staticmethod
    def _string_list(pairs):
        model = Gtk.StringList()
        for _value, label in pairs:
            model.append(label)
        return model

    def _action_row(self, title, button_label, callback, destructive=False):
        """An ActionRow with a trailing button that invokes `callback()`."""
        btn = Gtk.Button(label=button_label)
        btn.set_valign(Gtk.Align.CENTER)
        btn.add_css_class("flat")
        if destructive:
            btn.add_css_class("destructive-action")
        btn.connect("clicked", lambda _b: callback())
        row = Adw.ActionRow(title=title)
        row.add_suffix(btn)
        row.set_activatable_widget(btn)
        return row

    @staticmethod
    def _reason_text(reason):
        """warp-cli reason may be a string or a nested object; make it readable."""
        if reason is None:
            return ""
        if isinstance(reason, str):
            return reason
        if isinstance(reason, dict):
            # e.g. {"SettingsChanged": {...}} -> "Settings changed"
            key = next(iter(reason), "")
            spaced = "".join(
                (" " + c if c.isupper() else c) for c in key
            ).strip()
            return spaced.capitalize()
        return str(reason)

    def _set_status_icon(self, status):
        tex = status_texture(status)
        if tex is not None:
            self.status_image.set_from_paintable(tex)
        else:
            name = "network-vpn-symbolic" if status == "Connected" \
                else "network-vpn-disabled-symbolic"
            self.status_image.set_from_icon_name(name)

    # -- status polling -----------------------------------------------------
    def _poll_tick(self):
        if not self._busy:
            self.refresh_status()
        return True  # keep the timer running

    def refresh_status(self):
        run_async(["--json", "status"], self._on_status)

    def _on_status(self, ok, out, err):
        if not ok:
            self.status_title.set_label("Service unavailable")
            self.status_subtitle.set_label(err or "Could not reach warp-svc")
            self.status_image.set_from_icon_name("dialog-warning-symbolic")
            return False

        try:
            data = json.loads(out)
        except (json.JSONDecodeError, ValueError):
            data = {"status": out, "reason": ""}

        status = data.get("status", "Unknown")
        reason = self._reason_text(data.get("reason"))
        connected = status == "Connected"

        self.status_title.set_label(status)
        self.status_subtitle.set_label(reason or " ")
        self._set_status_icon(status)

        # Keep both connect switches in sync WITHOUT re-firing handlers.
        self._sync_connect(connected)
        return False

    def _sync_connect(self, connected):
        for switch, handler in (
            (self.connect_switch, self._switch_handler),
            (self.connect_switch_big, self._big_switch_handler),
        ):
            switch.handler_block(handler)
            switch.set_active(connected)
            switch.handler_unblock(handler)
        # Row title must reflect the real state, not stay a static label.
        self.connect_switch.set_title("Connected" if connected else "Disconnected")

    def _set_connect_sensitive(self, sensitive):
        self.connect_switch.set_sensitive(sensitive)
        self.connect_switch_big.set_sensitive(sensitive)

    # -- actions ------------------------------------------------------------
    def on_switch_toggled(self, switch, _param):
        if self._busy:
            return
        self._busy = True
        self._set_connect_sensitive(False)
        want_connect = switch.get_active()
        action = "connect" if want_connect else "disconnect"

        def done(ok, out, err):
            self._busy = False
            self._set_connect_sensitive(True)
            if not ok:
                self.toast(err or f"Failed to {action}")
            self.refresh_status()
            return False

        run_async([action], done)

    def on_mode_changed(self, combo, _param):
        idx = combo.get_selected()
        if idx < 0 or idx >= len(MODES):
            return
        value = MODES[idx][0]
        if value == self._current_mode:
            return
        self._current_mode = value

        def done(ok, out, err):
            if ok:
                self.toast(f"Mode set to {value}")
            else:
                self.toast(err or "Failed to set mode")
            return False

        run_async(["mode", value], done)

    def on_protocol_changed(self, combo, _param):
        idx = combo.get_selected()
        if idx < 0 or idx >= len(PROTOCOLS):
            return
        value = PROTOCOLS[idx][0]
        if value == self._current_protocol:
            return
        self._current_protocol = value

        def done(ok, out, err):
            self.toast(f"Protocol set to {value}" if ok
                       else (err or "Failed to set protocol"))
            return False

        run_async(["tunnel", "protocol", "set", value], done)

    def on_families_changed(self, combo, _param):
        idx = combo.get_selected()
        if idx < 0 or idx >= len(FAMILIES):
            return
        value = FAMILIES[idx][0]

        def done(ok, out, err):
            self.toast(f"Families Mode: {FAMILIES[idx][1]}" if ok
                       else (err or "Failed to set Families Mode"))
            return False

        run_async(["dns", "families", value], done)

    def on_dns_log_toggled(self, switch, _param):
        arg = "enable" if switch.get_active() else "disable"

        def done(ok, out, err):
            if not ok:
                self.toast(err or "Failed to change DNS logging")
            else:
                self.toast(f"DNS logging {arg}d")
            return False

        run_async(["dns", "log", arg], done)

    def on_trusted_toggled(self, kind, switch):
        # "Disable on Wi-Fi/Ethernet" maps to enabling the trusted-network rule.
        arg = "enable" if switch.get_active() else "disable"

        def done(ok, out, err):
            if not ok:
                self.toast(err or f"Failed to update {kind} rule")
            return False

        run_async(["trusted", kind, arg], done)

    def on_speed_test(self):
        self.toast("Running speed test…")
        self._run_to_dialog("Speed test", ["debug", "speed-test"])

    # -- maintenance actions ------------------------------------------------
    def _simple_action(self, args, ok_msg, reload_reg=False):
        def done(ok, out, err):
            self.toast(ok_msg if ok else (err or out or "Command failed"))
            if ok and reload_reg:
                self.load_registration()
            self.refresh_status()
            return False

        run_async(args, done)

    def on_rotate_keys(self):
        self._confirm(
            "Rotate tunnel keys?",
            "Generates a new key-pair while keeping your registration. The "
            "tunnel will briefly reconnect.",
            "Rotate",
            lambda: self._simple_action(
                ["tunnel", "rotate-keys"], "Keys rotated"),
        )

    def on_apply_license(self):
        dialog = Adw.MessageDialog(
            transient_for=self,
            heading="Apply WARP+ license",
            body="Enter a license key to attach this device to a different "
                 "account (e.g. to activate WARP+).",
        )
        entry = Gtk.Entry()
        entry.set_placeholder_text("xxxxxxxx-xxxxxxxx-xxxxxxxx")
        dialog.set_extra_child(entry)
        dialog.add_response("cancel", "Cancel")
        dialog.add_response("ok", "Apply")
        dialog.set_response_enabled("ok", False)
        dialog.set_default_response("ok")
        dialog.set_close_response("cancel")
        entry.connect(
            "changed",
            lambda e: dialog.set_response_enabled("ok", bool(e.get_text().strip())),
        )

        def resp(_d, response):
            if response == "ok":
                key = entry.get_text().strip()
                self._simple_action(
                    ["registration", "license", key],
                    "License applied", reload_reg=True)

        dialog.connect("response", resp)
        dialog.present()

    def on_reset_settings(self):
        self._confirm(
            "Reset settings to default?",
            "Restores all application settings to their defaults. Your "
            "registration is kept.",
            "Reset",
            lambda: self._simple_action(
                ["settings", "reset"], "Settings reset", reload_reg=False),
            destructive=True,
        )

    def on_reregister(self):
        self._confirm(
            "Re-register this device?",
            "Creates a fresh registration for this device on the WARP service.",
            "Re-register",
            lambda: self._simple_action(
                ["registration", "new"], "Re-registered", reload_reg=True),
            destructive=True,
        )

    def on_delete_registration(self):
        self._confirm(
            "Delete registration?",
            "Removes this device's registration from the WARP service. You "
            "will need to re-register before connecting again.",
            "Delete",
            lambda: self._simple_action(
                ["registration", "delete"], "Registration deleted",
                reload_reg=True),
            destructive=True,
        )

    # -- info loaders -------------------------------------------------------
    def load_registration(self):
        def done(ok, out, err):
            if not ok:
                return False
            info = {}
            for line in out.splitlines():
                if ":" in line:
                    k, _, v = line.partition(":")
                    info[k.strip()] = v.strip()
            acct = info.get("Account type", "—")
            if "ID" in info:
                acct = f"{acct}"
            self.account_row.set_subtitle(info.get("Account ID", acct))
            self.account_row.set_title(f"Account ({info.get('Account type', '?')})")
            self.device_row.set_subtitle(info.get("Device ID", "—"))
            return False

        run_async(["registration", "show"], done)

    def load_settings(self):
        """Read `settings list` once to sync mode, protocol and trusted toggles."""
        def done(ok, out, err):
            if not ok:
                return False
            mode = protocol = None
            wifi = ethernet = False
            for line in out.splitlines():
                # Lines look like "(default)\tMode: Warp"; keep the part after
                # the source tag, then split on the first colon.
                label = line.split("\t", 1)[1] if "\t" in line else line.strip()
                key, sep, value = label.partition(":")
                if not sep:
                    continue
                key = key.strip().lower()
                value = value.strip()
                if key == "mode":
                    mode = value.lower()
                elif key == "warp tunnel protocol":
                    protocol = value
                elif key == "disabled for wifi":
                    wifi = value.lower() == "true"
                elif key == "disabled for ethernet":
                    ethernet = value.lower() == "true"

            if mode:
                self._select_value(
                    self.mode_row, self._mode_handler, MODES, mode)
                self._current_mode = mode
            if protocol:
                self._select_value(
                    self.protocol_row, self._protocol_handler,
                    PROTOCOLS, protocol)
                self._current_protocol = protocol
            self._set_switch(self.wifi_row, self._wifi_handler, wifi)
            self._set_switch(self.ethernet_row, self._ethernet_handler, ethernet)
            return False

        run_async(["settings", "list"], done)

    @staticmethod
    def _select_value(combo, handler, pairs, value):
        """Set a ComboRow to the row whose value matches, without re-firing."""
        for i, (val, _label) in enumerate(pairs):
            if val.lower() == value.lower():
                combo.handler_block(handler)
                combo.set_selected(i)
                combo.handler_unblock(handler)
                break

    @staticmethod
    def _set_switch(switch, handler, active):
        switch.handler_block(handler)
        switch.set_active(active)
        switch.handler_unblock(handler)

    # -- dialogs ------------------------------------------------------------
    @staticmethod
    def _parse_stats(raw):
        """Group `warp-cli stats` into [(category, [(name, value), …]), …].

        Categories are flush-left lines ending in ':'; metrics are tab-indented
        lines like 'doh_avg_ms (count = 4, avg = 0.0000)'.
        """
        sections = []
        title = None
        metrics = []
        for line in raw.splitlines():
            if not line.strip():
                continue
            if line.startswith((" ", "\t")):
                text = line.strip()
                name, sep, rest = text.partition(" (")
                value = rest[:-1] if (sep and rest.endswith(")")) else rest
                metrics.append((name, value))
            else:
                if title is not None:
                    sections.append((title, metrics))
                title = line.strip().rstrip(":")
                metrics = []
        if title is not None:
            sections.append((title, metrics))
        return sections

    def _make_scroll_dialog(self, title, copy_text):
        """Build a scrollable dialog window; returns (win, content_box).

        Header bar carries a close button (window controls) plus a copy button
        when `copy_text` is given. Escape also closes it.
        """
        win = Adw.Window(transient_for=self, modal=True, title=title)
        win.set_default_size(460, 620)
        win.set_size_request(360, 360)

        toolbar = Adw.ToolbarView()
        header = Adw.HeaderBar()
        if copy_text:
            copy_btn = Gtk.Button(icon_name="edit-copy-symbolic")
            copy_btn.set_tooltip_text("Copy")
            copy_btn.connect(
                "clicked",
                lambda _b: (self.get_clipboard().set(copy_text),
                            self.toast("Copied")),
            )
            header.pack_end(copy_btn)
        toolbar.add_top_bar(header)

        scroller = Gtk.ScrolledWindow(
            hscrollbar_policy=Gtk.PolicyType.NEVER,
            vscrollbar_policy=Gtk.PolicyType.AUTOMATIC,
        )
        scroller.set_vexpand(True)

        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=16)
        box.set_margin_top(12)
        box.set_margin_bottom(18)
        box.set_margin_start(16)
        box.set_margin_end(16)

        scroller.set_child(box)
        toolbar.set_content(scroller)
        win.set_content(toolbar)

        esc = Gtk.Shortcut(
            trigger=Gtk.ShortcutTrigger.parse_string("Escape"),
            action=Gtk.CallbackAction.new(lambda *_: (win.close(), True)[1]),
        )
        ctrl = Gtk.ShortcutController()
        ctrl.add_shortcut(esc)
        win.add_controller(ctrl)
        return win, box

    def _run_to_dialog(self, title, args, structured=False):
        """Run a warp-cli command and show its output in a scroll dialog."""
        def done(ok, out, err):
            body = out if ok else (err or "No data")
            if structured and ok and self._parse_stats(body):
                self._show_stats_dialog(title, body)
            else:
                self._show_text_output(title, body)
            return False

        run_async(args, done)

    def _show_stats_dialog(self, title, raw):
        win, box = self._make_scroll_dialog(title, raw)
        for category, metrics in self._parse_stats(raw):
            head = Gtk.Label(label=category)
            head.set_xalign(0)
            head.set_wrap(True)
            head.add_css_class("heading")

            grid = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
            grid.set_margin_start(8)
            grid.set_margin_top(2)
            for name, value in metrics:
                row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
                name_lbl = Gtk.Label(label=name)
                name_lbl.set_xalign(0)
                name_lbl.set_wrap(True)
                name_lbl.set_hexpand(True)
                name_lbl.add_css_class("monospace")
                val_lbl = Gtk.Label(label=value)
                val_lbl.set_xalign(1)
                val_lbl.set_wrap(True)
                val_lbl.add_css_class("monospace")
                val_lbl.add_css_class("dim-label")
                row.append(name_lbl)
                row.append(val_lbl)
                grid.append(row)

            box.append(head)
            box.append(grid)
        win.present()

    def _show_text_output(self, title, body):
        win, box = self._make_scroll_dialog(title, body)
        label = Gtk.Label(label=body or "(no data)")
        label.set_xalign(0)
        label.set_yalign(0)
        label.set_wrap(True)
        label.set_selectable(True)
        label.add_css_class("monospace")
        box.append(label)
        win.present()

    def _confirm(self, heading, body, action_label, on_confirm,
                 destructive=False):
        dialog = Adw.MessageDialog(
            transient_for=self, heading=heading, body=body)
        dialog.add_response("cancel", "Cancel")
        dialog.add_response("ok", action_label)
        if destructive:
            dialog.set_response_appearance(
                "ok", Adw.ResponseAppearance.DESTRUCTIVE)
        dialog.set_default_response("cancel")
        dialog.set_close_response("cancel")
        dialog.connect(
            "response",
            lambda _d, response: on_confirm() if response == "ok" else None,
        )
        dialog.present()


class WarpApp(Adw.Application):
    def __init__(self):
        super().__init__(application_id=APP_ID)
        # The window/taskbar icon is set in WarpWindow._install_icons() once the
        # display (and the official icon search path) is available. On Wayland
        # the dock icon comes from the installed .desktop file (named like
        # APP_ID), which points at the official WARP app icon on disk.
        about = Gio.SimpleAction.new("about", None)
        about.connect("activate", self.on_about)
        self.add_action(about)

        # Theme: a stateful "app.theme" action drives libadwaita's color scheme.
        # Defaults to dark; the menu lets the user pick system/light/dark.
        self.style_manager = Adw.StyleManager.get_default()
        theme = Gio.SimpleAction.new_stateful(
            "theme", GLib.VariantType.new("s"), GLib.Variant("s", "dark")
        )
        theme.connect("activate", self.on_theme)
        self.add_action(theme)
        self._apply_theme("dark")

    _COLOR_SCHEMES = {
        "system": Adw.ColorScheme.DEFAULT,
        "light": Adw.ColorScheme.FORCE_LIGHT,
        "dark": Adw.ColorScheme.FORCE_DARK,
    }

    def on_theme(self, action, param):
        action.set_state(param)
        self._apply_theme(param.get_string())

    def _apply_theme(self, value):
        scheme = self._COLOR_SCHEMES.get(value, Adw.ColorScheme.DEFAULT)
        self.style_manager.set_color_scheme(scheme)

    def do_activate(self):
        win = self.props.active_window
        if not win:
            win = WarpWindow(self)
        win.present()

    def on_about(self, _action, _param):
        about = Adw.AboutWindow(
            transient_for=self.props.active_window,
            application_name="WARP GTK4",
            application_icon=app_icon_name(),
            developer_name="Custom build",
            version="0.2.2",
            comments=(
                "A minimal native GTK4/libadwaita GUI for the Cloudflare "
                "warp-cli daemon, built for systems where the official WARP "
                "app is unusable (e.g. Fedora 43, which dropped webkit2gtk3).\n\n"
                "Scope: this GUI only exposes features available to free, "
                "consumer WARP accounts — connect/disconnect, operating mode, "
                "tunnel protocol, Families Mode, DNS logging, trusted-network "
                "rules, diagnostics (stats, network info, speed test, devices, "
                "certificates) and account maintenance.\n\n"
                "Zero Trust / Teams, MDM, WARP Connector, split-tunnel, "
                "virtual-network and compliance-environment features are NOT "
                "implemented — manage those with warp-cli directly."
            ),
        )
        about.add_link(
            "Cloudflare WARP docs",
            "https://developers.cloudflare.com/warp-client/",
        )
        about.present()


def main():
    app = WarpApp()
    return app.run(None)


if __name__ == "__main__":
    raise SystemExit(main())
