#!/usr/bin/env python3
"""
CSEM Messenger — Clean Dark Minimalist GTK4 + Libadwaita App for CM5 (Phosh / postmarketOS).

Signal-inspired calm UI tailored for off-grid encrypted 433 MHz LoRa messaging:
  - End-to-end ChaCha20-Poly1305 AEAD encryption (os.urandom 12-byte nonces)
  - Adaptive WebP image compression & inline thumbnails
  - Stop-and-Wait ACK/NACK with live delivery indicators & tap-to-retry
  - Local offline SQLite message history (~/.local/share/csem/history.db)
  - Zero servers, zero telemetry, zero feeds
"""

from __future__ import annotations

import os
import sys
import time
from pathlib import Path
from typing import Dict

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
gi.require_version("Gdk", "4.0")
gi.require_version("GdkPixbuf", "2.0")

from gi.repository import Adw, Gdk, GdkPixbuf, Gio, GLib, Gtk

from csem_transport import (
    CSEMTransport,
    ChatMessage,
    DEFAULT_BAUD,
    DEFAULT_PORT,
)

APP_ID = "org.sphone.csem.Messenger"

CSS = """
window, .csem-root {
    background-color: #0e1116;
    color: #e6edf3;
}
headerbar {
    background-color: #141921;
    border-bottom: 1px solid #232a35;
    box-shadow: none;
    min-height: 52px;
}
.csem-title {
    font-size: 16px;
    font-weight: 700;
    color: #f0f6fc;
    letter-spacing: 0.02em;
}
.csem-subtitle {
    font-size: 11px;
    font-weight: 600;
    color: #8b949e;
}
.csem-dot-ok {
    color: #3fb950;
}
.csem-dot-off {
    color: #d29922;
}
.csem-chat-scroll {
    background-color: #0e1116;
}
.csem-bubble-out {
    background-color: #1f56c2;
    color: #ffffff;
    border-radius: 18px 18px 4px 18px;
    padding: 9px 13px;
}
.csem-bubble-in {
    background-color: #1b222c;
    color: #e6edf3;
    border: 1px solid #28313e;
    border-radius: 18px 18px 18px 4px;
    padding: 9px 13px;
}
.csem-msg-text {
    font-size: 14.5px;
    line-height: 1.38;
}
.csem-meta {
    font-size: 10.5px;
    color: rgba(255, 255, 255, 0.72);
    margin-top: 3px;
}
.csem-meta-in {
    font-size: 10.5px;
    color: #7d8590;
    margin-top: 3px;
}
.csem-meta-fail {
    font-size: 10.5px;
    font-weight: 600;
    color: #ffb4ab;
    margin-top: 3px;
}
.csem-caption {
    font-size: 11.5px;
    color: rgba(255, 255, 255, 0.85);
    margin-top: 5px;
}
.csem-img-frame {
    border-radius: 12px;
}
.csem-composer {
    background-color: #141921;
    border-top: 1px solid #232a35;
    padding: 8px 10px 10px 10px;
}
.csem-entry {
    background-color: #1e2530;
    color: #f0f6fc;
    border: 1px solid #303946;
    border-radius: 22px;
    padding: 8px 14px;
    font-size: 14.5px;
    min-height: 42px;
    caret-color: #58a6ff;
}
.csem-entry:focus-within {
    border-color: #3b82f6;
}
.csem-btn-icon {
    background-color: #1e2530;
    color: #c9d1d9;
    border: 1px solid #303946;
    border-radius: 22px;
    min-width: 44px;
    min-height: 44px;
}
.csem-btn-icon:hover {
    background-color: #27303f;
}
.csem-btn-send {
    background-color: #2563eb;
    color: #ffffff;
    border: none;
    border-radius: 22px;
    min-width: 44px;
    min-height: 44px;
}
.csem-btn-send:hover {
    background-color: #3b82f6;
}
.csem-empty-title {
    font-size: 19px;
    font-weight: 700;
    color: #e6edf3;
}
.csem-empty-sub {
    font-size: 13px;
    color: #8b949e;
}
.csem-card {
    background-color: #161b22;
    border: 1px solid #262e3a;
    border-radius: 12px;
    padding: 12px 14px;
}
.csem-k {
    font-size: 11.5px;
    color: #8b949e;
    font-weight: 600;
}
.csem-v {
    font-size: 13px;
    color: #e6edf3;
    font-family: monospace;
}
.csem-retry-btn {
    background-color: rgba(255, 180, 171, 0.16);
    color: #ffd8d3;
    border: 1px solid rgba(255, 180, 171, 0.35);
    border-radius: 10px;
    font-size: 11px;
    padding: 2px 8px;
    margin-top: 4px;
}
.csem-pill-btn {
    background-color: #1e2530;
    color: #c9d1d9;
    border: 1px solid #303946;
    border-radius: 18px;
    padding: 7px 14px;
    font-weight: 600;
}
.csem-pill-btn:hover {
    background-color: #27303f;
}
.csem-banner {
    background-color: #2b2112;
    border-bottom: 1px solid #59411b;
    color: #f3c87b;
    padding: 6px 12px;
    font-size: 12px;
}
"""


def _fmt_time(ts: float) -> str:
    return time.strftime("%H:%M", time.localtime(ts))


class MessageRow(Gtk.Box):
    """Single chat bubble (outgoing or incoming, text or WebP image)."""

    def __init__(self, msg: ChatMessage, on_retry) -> None:
        super().__init__(orientation=Gtk.Orientation.HORIZONTAL, spacing=0)
        self.msg = msg
        self._on_retry = on_retry

        self.set_margin_start(10)
        self.set_margin_end(10)
        self.set_margin_top(3)
        self.set_margin_bottom(3)

        is_out = msg.direction == "out"
        bubble = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        bubble.add_css_class("csem-bubble-out" if is_out else "csem-bubble-in")
        bubble.set_halign(Gtk.Align.END if is_out else Gtk.Align.START)

        if is_out:
            spacer = Gtk.Box()
            spacer.set_hexpand(True)
            self.append(spacer)
            self.append(bubble)
        else:
            self.append(bubble)
            spacer = Gtk.Box()
            spacer.set_hexpand(True)
            self.append(spacer)

        if msg.kind == "image" and msg.image_path and Path(msg.image_path).is_file():
            try:
                pic = Gtk.Picture.new_for_filename(msg.image_path)
                pic.set_can_shrink(True)
                pic.set_content_fit(Gtk.ContentFit.CONTAIN)
                pic.set_size_request(190, 140)
                pic.add_css_class("csem-img-frame")
                bubble.append(pic)
            except Exception:
                pass
            cap = Gtk.Label(label=msg.body)
            cap.set_wrap(True)
            cap.set_xalign(0.0)
            cap.set_max_width_chars(32)
            cap.add_css_class("csem-caption" if is_out else "csem-meta-in")
            bubble.append(cap)
        else:
            lbl = Gtk.Label(label=msg.body)
            lbl.set_wrap(True)
            lbl.set_wrap_mode(2)  # Pango.WrapMode.WORD_CHAR
            lbl.set_xalign(0.0)
            lbl.set_max_width_chars(32)
            lbl.set_selectable(True)
            lbl.add_css_class("csem-msg-text")
            bubble.append(lbl)

        meta_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        meta_row.set_halign(Gtk.Align.END if is_out else Gtk.Align.START)
        self._meta_label = Gtk.Label()
        meta_row.append(self._meta_label)
        bubble.append(meta_row)

        self._retry_btn = Gtk.Button(label="Retry")
        self._retry_btn.add_css_class("csem-retry-btn")
        self._retry_btn.set_halign(Gtk.Align.END)
        self._retry_btn.connect("clicked", lambda _b: self._on_retry(self.msg))
        bubble.append(self._retry_btn)

        self.update_status(msg.status, msg.progress)

    def update_status(self, status: str, progress: str = "") -> None:
        self.msg.status = status
        self.msg.progress = progress
        t = _fmt_time(self.msg.timestamp)

        self._meta_label.remove_css_class("csem-meta")
        self._meta_label.remove_css_class("csem-meta-in")
        self._meta_label.remove_css_class("csem-meta-fail")

        if self.msg.direction == "in":
            self._meta_label.set_label(f"{t} · E2EE")
            self._meta_label.add_css_class("csem-meta-in")
            self._retry_btn.set_visible(False)
            return

        if status == "sending":
            suffix = f" · {progress}" if progress else ""
            self._meta_label.set_label(f"{t} · Sending{suffix}…")
            self._meta_label.add_css_class("csem-meta")
            self._retry_btn.set_visible(False)
        elif status == "sent":
            self._meta_label.set_label(f"{t} · ✓ ACK")
            self._meta_label.add_css_class("csem-meta")
            self._retry_btn.set_visible(False)
        else:
            suffix = f" ({progress})" if progress else ""
            self._meta_label.set_label(f"{t} · Failed{suffix}")
            self._meta_label.add_css_class("csem-meta-fail")
            self._retry_btn.set_visible(True)


class InfoWindow(Gtk.Window):
    """Clean security, RF parameters & link diagnostics dialog."""

    def __init__(self, parent: Gtk.Window, transport: CSEMTransport, on_clear) -> None:
        super().__init__(transient_for=parent, modal=True, title="CSEM Link & Security")
        self.set_default_size(340, 460)
        self.add_css_class("csem-root")
        self._transport = transport
        self._on_clear = on_clear

        root = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        self.set_child(root)

        hb = Adw.HeaderBar()
        hb.set_show_end_title_buttons(True)
        root.append(hb)

        scroll = Gtk.ScrolledWindow()
        scroll.set_vexpand(True)
        root.append(scroll)

        body = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        body.set_margin_start(14)
        body.set_margin_end(14)
        body.set_margin_top(14)
        body.set_margin_bottom(16)
        scroll.set_child(body)

        # Security card
        sec_card = self._make_card(
            "End-to-End Encryption",
            [
                ("Cipher", "ChaCha20-Poly1305 AEAD"),
                ("Nonce", "96-bit os.urandom()"),
                ("AAD", "version + pkt_type"),
                ("Key Fingerprint", transport.fingerprint),
                ("Key File", str(transport.key_file)),
            ],
        )
        body.append(sec_card)

        # Radio card
        rf_card = self._make_card(
            "LoRa Radio & UART",
            [
                ("Serial Port", f"{transport.port} @ {transport.baud}"),
                ("Frequency", "433 MHz (SX1278 Ra-02)"),
                ("Modulation", "SF7 · BW 125 kHz · CR 4/5"),
                ("Sync Word / CRC", "0x12 · HW CRC ON"),
                ("Frame Format", "[0xAA, 0x55, len, payload]"),
                ("Max Packet", "236 B (≤ 255B FIFO)"),
            ],
        )
        body.append(rf_card)

        # Stats card
        st = transport.stats()
        stats_card = self._make_card(
            "Session Counters",
            [
                ("Status", "Connected" if transport.connected else f"Offline ({transport.last_error or 'closed'})"),
                ("TX Packets", str(st["tx"])),
                ("RX Packets", str(st["rx"])),
                ("ACKs Received", str(st["acks"])),
                ("Retries", str(st["retries"])),
                ("Bad Auth Tag", str(st["bad_tag"])),
            ],
        )
        body.append(stats_card)

        # Actions
        actions = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        actions.set_halign(Gtk.Align.FILL)

        reconn_btn = Gtk.Button(label="Reconnect Radio")
        reconn_btn.add_css_class("csem-pill-btn")
        reconn_btn.set_hexpand(True)
        reconn_btn.connect("clicked", self._handle_reconnect)
        actions.append(reconn_btn)

        ping_btn = Gtk.Button(label="Send Ping")
        ping_btn.add_css_class("csem-pill-btn")
        ping_btn.set_hexpand(True)
        ping_btn.connect("clicked", self._handle_ping)
        actions.append(ping_btn)
        body.append(actions)

        clear_btn = Gtk.Button(label="Clear Local History")
        clear_btn.add_css_class("csem-pill-btn")
        clear_btn.connect("clicked", self._handle_clear)
        body.append(clear_btn)

    def _make_card(self, heading: str, rows) -> Gtk.Box:
        card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        card.add_css_class("csem-card")
        h = Gtk.Label(label=heading)
        h.set_xalign(0.0)
        h.add_css_class("csem-title")
        card.append(h)

        for k, v in rows:
            r = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
            kl = Gtk.Label(label=k)
            kl.set_xalign(0.0)
            kl.set_hexpand(True)
            kl.add_css_class("csem-k")
            vl = Gtk.Label(label=v)
            vl.set_xalign(1.0)
            vl.set_selectable(True)
            vl.set_wrap(True)
            vl.add_css_class("csem-v")
            r.append(kl)
            r.append(vl)
            card.append(r)
        return card

    def _handle_reconnect(self, _btn) -> None:
        self._transport.connect()
        self.close()

    def _handle_ping(self, _btn) -> None:
        self._transport.send_text_async("ping")
        self.close()

    def _handle_clear(self, _btn) -> None:
        self._on_clear()
        self.close()


class CSEMWindow(Adw.ApplicationWindow):
    def __init__(self, app: Adw.Application, port: str = DEFAULT_PORT) -> None:
        super().__init__(application=app, title="CSEM")
        self.set_default_size(412, 720)
        self.add_css_class("csem-root")

        self._rows: Dict[int, MessageRow] = {}

        self.transport = CSEMTransport(
            port=port,
            baud=DEFAULT_BAUD,
            on_message=lambda m: GLib.idle_add(self._on_msg, m),
            on_status=lambda i, s, p: GLib.idle_add(self._on_status, i, s, p),
            on_connection=lambda ok, d: GLib.idle_add(self._on_conn, ok, d),
        )

        # Layout root
        root = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        self.set_content(root)

        # Header Bar
        hb = Adw.HeaderBar()
        title_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        title_box.set_valign(Gtk.Align.CENTER)
        title_lbl = Gtk.Label(label="CSEM")
        title_lbl.add_css_class("csem-title")
        self._sub_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=4)
        self._sub_box.set_halign(Gtk.Align.CENTER)
        self._dot_lbl = Gtk.Label(label="●")
        self._dot_lbl.add_css_class("csem-dot-off")
        self._sub_lbl = Gtk.Label(label="433 MHz · Connecting…")
        self._sub_lbl.add_css_class("csem-subtitle")
        self._sub_box.append(self._dot_lbl)
        self._sub_box.append(self._sub_lbl)
        title_box.append(title_lbl)
        title_box.append(self._sub_box)
        hb.set_title_widget(title_box)

        info_btn = Gtk.Button.new_from_icon_name("security-high-symbolic")
        info_btn.set_tooltip_text("Security & Radio Diagnostics")
        info_btn.connect("clicked", self._open_info)
        hb.pack_end(info_btn)

        root.append(hb)

        # Offline banner (hidden when connected)
        self._banner = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        self._banner.add_css_class("csem-banner")
        self._banner_lbl = Gtk.Label(label="Radio disconnected")
        self._banner_lbl.set_hexpand(True)
        self._banner_lbl.set_xalign(0.0)
        self._banner_lbl.set_wrap(True)
        banner_btn = Gtk.Button(label="Retry")
        banner_btn.connect("clicked", lambda _b: self.transport.connect())
        self._banner.append(self._banner_lbl)
        self._banner.append(banner_btn)
        self._banner.set_visible(False)
        root.append(self._banner)

        # Message area stack (Empty state vs Chat list)
        self._stack = Gtk.Stack()
        self._stack.set_vexpand(True)
        root.append(self._stack)

        empty = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        empty.set_valign(Gtk.Align.CENTER)
        empty.set_halign(Gtk.Align.CENTER)
        empty.set_margin_start(28)
        empty.set_margin_end(28)
        shield = Gtk.Image.new_from_icon_name("security-high-symbolic")
        shield.set_pixel_size(54)
        shield.set_opacity(0.65)
        e_title = Gtk.Label(label="Off-grid. Encrypted. Yours.")
        e_title.add_css_class("csem-empty-title")
        e_sub = Gtk.Label(
            label=f"ChaCha20-Poly1305 over 433 MHz LoRa\nKey fingerprint: {self.transport.fingerprint}"
        )
        e_sub.set_justify(Gtk.Justification.CENTER)
        e_sub.add_css_class("csem-empty-sub")
        e_ping = Gtk.Button(label="Send Test Ping")
        e_ping.add_css_class("csem-pill-btn")
        e_ping.set_halign(Gtk.Align.CENTER)
        e_ping.set_margin_top(6)
        e_ping.connect("clicked", lambda _b: self.transport.send_text_async("ping"))
        empty.append(shield)
        empty.append(e_title)
        empty.append(e_sub)
        empty.append(e_ping)
        self._stack.add_named(empty, "empty")

        self._scroll = Gtk.ScrolledWindow()
        self._scroll.add_css_class("csem-chat-scroll")
        self._scroll.set_vexpand(True)
        self._scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)

        self._msg_list = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        self._msg_list.set_margin_top(10)
        self._msg_list.set_margin_bottom(10)
        self._scroll.set_child(self._msg_list)
        self._stack.add_named(self._scroll, "chat")

        # Composer bar
        composer = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        composer.add_css_class("csem-composer")

        img_btn = Gtk.Button.new_from_icon_name("image-x-generic-symbolic")
        img_btn.add_css_class("csem-btn-icon")
        img_btn.set_tooltip_text("Send compressed WebP image")
        img_btn.connect("clicked", self._pick_image)
        composer.append(img_btn)

        self._entry = Gtk.Entry()
        self._entry.set_placeholder_text("Encrypted message…")
        self._entry.set_hexpand(True)
        self._entry.add_css_class("csem-entry")
        self._entry.connect("activate", self._send_text)
        composer.append(self._entry)

        send_btn = Gtk.Button.new_from_icon_name("mail-send-symbolic")
        send_btn.add_css_class("csem-btn-send")
        send_btn.set_tooltip_text("Send")
        send_btn.connect("clicked", self._send_text)
        composer.append(send_btn)

        root.append(composer)

        # Load offline history
        for msg in self.transport.store.load_all():
            self._append_row(msg, scroll=False)
        self._update_stack()
        GLib.idle_add(self._scroll_bottom)

        # Connect radio UART0
        self.transport.connect()
        self.connect("close-request", self._on_close)

    def _update_stack(self) -> None:
        self._stack.set_visible_child_name("chat" if self._rows else "empty")

    def _scroll_bottom(self) -> bool:
        adj = self._scroll.get_vadjustment()
        adj.set_value(adj.get_upper())
        return False

    def _append_row(self, msg: ChatMessage, scroll: bool = True) -> None:
        row = MessageRow(msg, on_retry=self.transport.retry_message_async)
        self._rows[msg.db_id] = row
        self._msg_list.append(row)
        self._update_stack()
        if scroll:
            GLib.timeout_add(60, self._scroll_bottom)

    def _on_msg(self, msg: ChatMessage) -> bool:
        self._append_row(msg, scroll=True)
        return False

    def _on_status(self, db_id: int, status: str, progress: str) -> bool:
        row = self._rows.get(db_id)
        if row:
            row.update_status(status, progress)
        return False

    def _on_conn(self, ok: bool, detail: str) -> bool:
        self._dot_lbl.remove_css_class("csem-dot-ok")
        self._dot_lbl.remove_css_class("csem-dot-off")
        if ok:
            self._dot_lbl.add_css_class("csem-dot-ok")
            self._sub_lbl.set_label(f"433 MHz · E2EE · {self.transport.fingerprint}")
            self._banner.set_visible(False)
        else:
            self._dot_lbl.add_css_class("csem-dot-off")
            self._sub_lbl.set_label("433 MHz · Offline")
            self._banner_lbl.set_label(f"Radio offline: {detail}")
            self._banner.set_visible(True)
        return False

    def _send_text(self, _widget) -> None:
        txt = self._entry.get_text().strip()
        if not txt:
            return
        self._entry.set_text("")
        self.transport.send_text_async(txt)

    def _pick_image(self, _btn) -> None:
        flt = Gtk.FileFilter()
        flt.set_name("Images (PNG, JPEG, WebP)")
        flt.add_mime_type("image/png")
        flt.add_mime_type("image/jpeg")
        flt.add_mime_type("image/webp")

        if hasattr(Gtk, "FileDialog"):
            dlg = Gtk.FileDialog()
            dlg.set_title("Choose image to compress & send")
            filters = Gio.ListStore.new(Gtk.FileFilter)
            filters.append(flt)
            dlg.set_filters(filters)
            dlg.open(self, None, self._on_file_dialog_done)
        else:
            chooser = Gtk.FileChooserNative.new(
                "Choose image", self, Gtk.FileChooserAction.OPEN, "Send", "Cancel"
            )
            chooser.add_filter(flt)
            chooser.connect("response", self._on_chooser_response)
            chooser.show()
            self._chooser_ref = chooser

    def _on_file_dialog_done(self, dlg, res) -> None:
        try:
            f = dlg.open_finish(res)
            if f and f.get_path():
                self.transport.send_image_async(f.get_path())
        except Exception:
            pass

    def _on_chooser_response(self, chooser, resp) -> None:
        if resp == Gtk.ResponseType.ACCEPT:
            f = chooser.get_file()
            if f and f.get_path():
                self.transport.send_image_async(f.get_path())
        chooser.destroy()

    def _open_info(self, _btn) -> None:
        win = InfoWindow(self, self.transport, on_clear=self._clear_history)
        win.present()

    def _clear_history(self) -> None:
        self.transport.store.clear()
        for row in list(self._rows.values()):
            self._msg_list.remove(row)
        self._rows.clear()
        self._update_stack()

    def _on_close(self, _win) -> bool:
        self.transport.close()
        return False


class CSEMApp(Adw.Application):
    def __init__(self, port: str = DEFAULT_PORT) -> None:
        super().__init__(application_id=APP_ID, flags=Gio.ApplicationFlags.FLAGS_NONE)
        self._port = port

    def do_startup(self) -> None:
        Adw.Application.do_startup(self)
        sm = Adw.StyleManager.get_default()
        sm.set_color_scheme(Adw.ColorScheme.FORCE_DARK)

        provider = Gtk.CssProvider()
        provider.load_from_data(CSS.encode("utf-8"))
        display = Gdk.Display.get_default()
        if display:
            Gtk.StyleContext.add_provider_for_display(
                display, provider, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION
            )

    def do_activate(self) -> None:
        win = self.props.active_window
        if not win:
            win = CSEMWindow(self, port=self._port)
        win.present()


def main() -> None:
    port = os.environ.get("CSEM_PORT", DEFAULT_PORT)
    if "--port" in sys.argv:
        i = sys.argv.index("--port")
        if i + 1 < len(sys.argv):
            port = sys.argv[i + 1]
    app = CSEMApp(port=port)
    raise SystemExit(app.run([sys.argv[0]]))


if __name__ == "__main__":
    main()
