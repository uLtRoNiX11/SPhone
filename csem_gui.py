#!/usr/bin/env python3
"""
csem. — Minimalist Black Monochrome GTK4 + Libadwaita Messenger (CM5 / Phosh)

Features:
  - Pure black monochrome theme (#000000 / #FFFFFF) + Geist Mono font
  - Multi-contact device list (each device with its own ChaCha20-Poly1305 key)
  - Reliable WebP image previews (Pillow -> PNG -> Gdk.Texture) + tap-to-open Lightbox Viewer
  - Full-screen image zoom toggle + Save Copy to ~/Pictures
  - Stop-and-Wait ACK/NACK with live delivery indicators & tap-to-retry
"""

from __future__ import annotations

import io
import os
import shutil
import sys
import time
from pathlib import Path
from typing import Dict, Optional

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
gi.require_version("Gdk", "4.0")

from gi.repository import Adw, Gdk, Gio, GLib, Gtk
from PIL import Image

from csem_transport import (
    CSEMTransport,
    ChatMessage,
    Contact,
    DEFAULT_BAUD,
    DEFAULT_PORT,
)
from lora_core import CSEMCodec

APP_ID = "org.sphone.csem.Messenger"

CSS = """
window, .csem-root {
    background-color: #000000;
    color: #ffffff;
    font-family: "Geist Mono", monospace;
}
headerbar {
    background-color: #000000;
    border-bottom: 1px solid #222222;
    box-shadow: none;
    min-height: 54px;
}
headerbar button {
    color: #ffffff;
}
.csem-brand {
    font-size: 17px;
    font-weight: 700;
    color: #ffffff;
    letter-spacing: -0.03em;
}
.csem-subtitle {
    font-size: 10.5px;
    font-weight: 500;
    color: #888888;
}
.csem-dot-ok { color: #ffffff; }
.csem-dot-off { color: #555555; }
.csem-chat-scroll {
    background-color: #000000;
}
.csem-bubble-out {
    background-color: #ffffff;
    color: #000000;
    border-radius: 14px 14px 3px 14px;
    padding: 9px 13px;
}
.csem-bubble-in {
    background-color: #111111;
    color: #f5f5f5;
    border: 1px solid #262626;
    border-radius: 14px 14px 14px 3px;
    padding: 9px 13px;
}
.csem-msg-text {
    font-size: 13.5px;
    line-height: 1.42;
}
.csem-meta-out {
    font-size: 10px;
    color: rgba(0, 0, 0, 0.58);
    margin-top: 3px;
}
.csem-meta-in {
    font-size: 10px;
    color: #737373;
    margin-top: 3px;
}
.csem-meta-fail {
    font-size: 10px;
    font-weight: 700;
    color: #000000;
    margin-top: 3px;
}
.csem-caption-out {
    font-size: 10.5px;
    color: rgba(0, 0, 0, 0.72);
    margin-top: 4px;
}
.csem-img-btn {
    padding: 0;
    background: transparent;
    border: none;
    border-radius: 10px;
}
.csem-img-btn:hover {
    opacity: 0.9;
}
.csem-composer {
    background-color: #000000;
    border-top: 1px solid #222222;
    padding: 8px 10px 10px 10px;
}
.csem-entry {
    background-color: #0d0d0d;
    color: #ffffff;
    border: 1px solid #2e2e2e;
    border-radius: 10px;
    padding: 8px 12px;
    font-size: 13.5px;
    font-family: "Geist Mono", monospace;
    min-height: 44px;
    caret-color: #ffffff;
}
.csem-entry:focus-within {
    border-color: #ffffff;
}
.csem-btn-icon {
    background-color: #111111;
    color: #ffffff;
    border: 1px solid #2e2e2e;
    border-radius: 10px;
    min-width: 44px;
    min-height: 44px;
}
.csem-btn-icon:hover { background-color: #1f1f1f; }
.csem-btn-send {
    background-color: #ffffff;
    color: #000000;
    border: none;
    border-radius: 10px;
    min-width: 44px;
    min-height: 44px;
}
.csem-btn-send:hover { background-color: #e5e5e5; }
.csem-empty-title {
    font-size: 20px;
    font-weight: 700;
    color: #ffffff;
    letter-spacing: -0.03em;
}
.csem-empty-sub {
    font-size: 12px;
    color: #888888;
}
.csem-card {
    background-color: #0a0a0a;
    border: 1px solid #262626;
    border-radius: 10px;
    padding: 12px 14px;
}
.csem-contact-row {
    background-color: #0a0a0a;
    border: 1px solid #262626;
    border-radius: 10px;
    padding: 11px 13px;
}
.csem-contact-row:hover {
    border-color: #555555;
    background-color: #141414;
}
.csem-contact-active {
    border-color: #ffffff;
}
.csem-k {
    font-size: 11px;
    color: #777777;
    font-weight: 500;
}
.csem-v {
    font-size: 12px;
    color: #ffffff;
    font-family: "Geist Mono", monospace;
}
.csem-retry-btn {
    background-color: #000000;
    color: #ffffff;
    border: 1px solid #000000;
    border-radius: 6px;
    font-size: 10.5px;
    font-weight: 600;
    padding: 2px 9px;
    margin-top: 4px;
}
.csem-pill-btn {
    background-color: #111111;
    color: #ffffff;
    border: 1px solid #333333;
    border-radius: 8px;
    padding: 7px 14px;
    font-size: 12px;
    font-weight: 600;
}
.csem-pill-btn:hover { background-color: #222222; }
.csem-primary-btn {
    background-color: #ffffff;
    color: #000000;
    border: none;
    border-radius: 8px;
    padding: 8px 14px;
    font-size: 12px;
    font-weight: 700;
}
.csem-primary-btn:hover { background-color: #e5e5e5; }
.csem-banner {
    background-color: #141414;
    border-bottom: 1px solid #333333;
    color: #cccccc;
    padding: 6px 12px;
    font-size: 11.5px;
}
.csem-viewer-bar {
    background-color: #000000;
    border-top: 1px solid #222222;
    padding: 10px 14px;
}
"""


def _fmt_time(ts: float) -> str:
    return time.strftime("%H:%M", time.localtime(ts)) if ts > 0 else ""


def _load_texture_safe(path: str) -> tuple[Optional[Gdk.Texture], Optional[tuple[int, int]]]:
    """Load WebP/PNG/JPEG cleanly via Pillow -> PNG bytes -> Gdk.Texture (immune to glycin bugs)."""
    try:
        with Image.open(path) as im:
            im = im.convert("RGBA")
            size = im.size
            buf = io.BytesIO()
            im.save(buf, format="PNG")
            tex = Gdk.Texture.new_from_bytes(GLib.Bytes.new(buf.getvalue()))
            return tex, size
    except Exception:
        try:
            tex = Gdk.Texture.new_from_filename(path)
            return tex, (tex.get_width(), tex.get_height())
        except Exception:
            return None, None


class ImageViewerWindow(Gtk.Window):
    """Full-screen pure-black image lightbox viewer with zoom toggle & save."""

    def __init__(self, parent: Gtk.Window, image_path: str, caption: str) -> None:
        super().__init__(transient_for=parent, modal=True, title="image.")
        self.set_default_size(460, 640)
        self.add_css_class("csem-root")
        self._image_path = image_path
        self._zoomed = False

        root = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        self.set_child(root)

        hb = Adw.HeaderBar()
        hb.set_show_end_title_buttons(True)
        title = Gtk.Label(label="image.")
        title.add_css_class("csem-brand")
        hb.set_title_widget(title)
        root.append(hb)

        self._scroll = Gtk.ScrolledWindow()
        self._scroll.set_vexpand(True)
        self._scroll.set_hexpand(True)
        root.append(self._scroll)

        tex, size = _load_texture_safe(image_path)
        self._orig_size = size or (160, 160)
        self._pic = Gtk.Picture()
        if tex:
            self._pic.set_paintable(tex)
        self._pic.set_can_shrink(True)
        self._pic.set_content_fit(Gtk.ContentFit.CONTAIN)
        self._pic.set_margin_start(12)
        self._pic.set_margin_end(12)
        self._pic.set_margin_top(12)
        self._pic.set_margin_bottom(12)
        self._scroll.set_child(self._pic)

        bar = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        bar.add_css_class("csem-viewer-bar")

        fsize = Path(image_path).stat().st_size / 1024 if Path(image_path).is_file() else 0
        self._info = Gtk.Label(label=f"{self._orig_size[0]}×{self._orig_size[1]} · {fsize:.1f} kb")
        self._info.set_xalign(0.0)
        self._info.set_hexpand(True)
        self._info.add_css_class("csem-k")
        bar.append(self._info)

        self._zoom_btn = Gtk.Button(label="zoom 2x")
        self._zoom_btn.add_css_class("csem-pill-btn")
        self._zoom_btn.connect("clicked", self._toggle_zoom)
        bar.append(self._zoom_btn)

        save_btn = Gtk.Button(label="save")
        save_btn.add_css_class("csem-primary-btn")
        save_btn.connect("clicked", self._save_copy)
        bar.append(save_btn)

        root.append(bar)

    def _toggle_zoom(self, _btn) -> None:
        self._zoomed = not self._zoomed
        if self._zoomed:
            self._pic.set_can_shrink(False)
            self._pic.set_size_request(self._orig_size[0] * 2, self._orig_size[1] * 2)
            self._zoom_btn.set_label("fit")
        else:
            self._pic.set_can_shrink(True)
            self._pic.set_size_request(-1, -1)
            self._zoom_btn.set_label("zoom 2x")

    def _save_copy(self, _btn) -> None:
        pics_dir = Path.home() / "Pictures"
        pics_dir.mkdir(parents=True, exist_ok=True)
        dst = pics_dir / Path(self._image_path).name
        try:
            shutil.copy2(self._image_path, dst)
            self._info.set_label(f"saved -> ~/Pictures/{dst.name}")
        except Exception as exc:
            self._info.set_label(f"save error: {exc}")


class AddContactWindow(Gtk.Window):
    """Minimalist black dialog to add a paired device / contact."""

    def __init__(self, parent: Gtk.Window, on_save) -> None:
        super().__init__(transient_for=parent, modal=True, title="new contact.")
        self.set_default_size(360, 390)
        self.add_css_class("csem-root")
        self._on_save = on_save

        root = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        self.set_child(root)

        hb = Adw.HeaderBar()
        t = Gtk.Label(label="new contact.")
        t.add_css_class("csem-brand")
        hb.set_title_widget(t)
        root.append(hb)

        body = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        body.set_margin_start(16)
        body.set_margin_end(16)
        body.set_margin_top(16)
        body.set_margin_bottom(16)
        root.append(body)

        self._name = Gtk.Entry()
        self._name.set_placeholder_text("device name (e.g. phone 2)")
        self._name.add_css_class("csem-entry")
        body.append(self._name)

        self._note = Gtk.Entry()
        self._note.set_placeholder_text("note (optional)")
        self._note.add_css_class("csem-entry")
        body.append(self._note)

        key_lbl = Gtk.Label(label="64-hex ChaCha20-Poly1305 key:")
        key_lbl.set_xalign(0.0)
        key_lbl.add_css_class("csem-k")
        body.append(key_lbl)

        self._key = Gtk.Entry()
        self._key.set_placeholder_text("paste 64 hex chars or generate")
        self._key.add_css_class("csem-entry")
        body.append(self._key)

        self._err = Gtk.Label(label="")
        self._err.set_xalign(0.0)
        self._err.set_wrap(True)
        self._err.add_css_class("csem-k")
        body.append(self._err)

        gen_btn = Gtk.Button(label="generate new key")
        gen_btn.add_css_class("csem-pill-btn")
        gen_btn.connect("clicked", self._gen_key)
        body.append(gen_btn)

        save_btn = Gtk.Button(label="add contact")
        save_btn.add_css_class("csem-primary-btn")
        save_btn.connect("clicked", self._save)
        body.append(save_btn)

    def _gen_key(self, _btn) -> None:
        k = CSEMCodec.generate_key()
        self._key.set_text(k.hex())
        self._err.set_label(f"fp: {CSEMCodec(k).fingerprint} — copy this key to the peer")

    def _save(self, _btn) -> None:
        name = self._name.get_text().strip()
        if not name:
            self._err.set_label("enter a contact name.")
            return
        try:
            self._on_save(name, self._key.get_text().strip(), self._note.get_text().strip())
            self.close()
        except Exception as exc:
            self._err.set_label(f"invalid key: {exc}")


class MessageRow(Gtk.Box):
    """Single monochrome chat bubble with clickable WebP lightbox."""

    def __init__(self, msg: ChatMessage, on_retry, on_view_image) -> None:
        super().__init__(orientation=Gtk.Orientation.HORIZONTAL, spacing=0)
        self.msg = msg
        self._on_retry = on_retry
        self._on_view_image = on_view_image

        self.set_margin_start(10)
        self.set_margin_end(10)
        self.set_margin_top(3)
        self.set_margin_bottom(3)

        is_out = msg.direction == "out"
        bubble = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        bubble.add_css_class("csem-bubble-out" if is_out else "csem-bubble-in")
        bubble.set_halign(Gtk.Align.END if is_out else Gtk.Align.START)

        if is_out:
            sp = Gtk.Box()
            sp.set_hexpand(True)
            self.append(sp)
            self.append(bubble)
        else:
            self.append(bubble)
            sp = Gtk.Box()
            sp.set_hexpand(True)
            self.append(sp)

        if msg.kind == "image" and msg.image_path and Path(msg.image_path).is_file():
            tex, size = _load_texture_safe(msg.image_path)
            if tex:
                pic = Gtk.Picture.new_for_paintable(tex)
                pic.set_can_shrink(True)
                pic.set_content_fit(Gtk.ContentFit.CONTAIN)
                pic.set_size_request(210, 160)
                img_btn = Gtk.Button()
                img_btn.add_css_class("csem-img-btn")
                img_btn.set_child(pic)
                img_btn.set_tooltip_text("Tap to view full screen")
                img_btn.connect("clicked", lambda _b: self._on_view_image(msg.image_path, msg.body))
                bubble.append(img_btn)
            else:
                miss = Gtk.Label(label="[unable to decode image]")
                miss.add_css_class("csem-meta-out" if is_out else "csem-meta-in")
                bubble.append(miss)

            dim_txt = f"{msg.body} · tap to open"
            cap = Gtk.Label(label=dim_txt)
            cap.set_wrap(True)
            cap.set_xalign(0.0)
            cap.set_max_width_chars(30)
            cap.add_css_class("csem-caption-out" if is_out else "csem-meta-in")
            bubble.append(cap)
        else:
            lbl = Gtk.Label(label=msg.body)
            lbl.set_wrap(True)
            lbl.set_wrap_mode(2)
            lbl.set_xalign(0.0)
            lbl.set_max_width_chars(32)
            lbl.set_selectable(True)
            lbl.add_css_class("csem-msg-text")
            bubble.append(lbl)

        self._meta_label = Gtk.Label()
        self._meta_label.set_halign(Gtk.Align.END if is_out else Gtk.Align.START)
        bubble.append(self._meta_label)

        self._retry_btn = Gtk.Button(label="retry")
        self._retry_btn.add_css_class("csem-retry-btn")
        self._retry_btn.set_halign(Gtk.Align.END)
        self._retry_btn.connect("clicked", lambda _b: self._on_retry(self.msg))
        bubble.append(self._retry_btn)

        self.update_status(msg.status, msg.progress)

    def update_status(self, status: str, progress: str = "") -> None:
        self.msg.status = status
        self.msg.progress = progress
        t = _fmt_time(self.msg.timestamp)

        for cls in ("csem-meta-out", "csem-meta-in", "csem-meta-fail"):
            self._meta_label.remove_css_class(cls)

        if self.msg.direction == "in":
            self._meta_label.set_label(f"{t} · e2ee")
            self._meta_label.add_css_class("csem-meta-in")
            self._retry_btn.set_visible(False)
            return

        if status == "sending":
            suf = f" · {progress}" if progress else ""
            self._meta_label.set_label(f"{t} · sending{suf}")
            self._meta_label.add_css_class("csem-meta-out")
            self._retry_btn.set_visible(False)
        elif status == "sent":
            self._meta_label.set_label(f"{t} · ✓ ack")
            self._meta_label.add_css_class("csem-meta-out")
            self._retry_btn.set_visible(False)
        else:
            suf = f" ({progress})" if progress else ""
            self._meta_label.set_label(f"{t} · fail{suf}")
            self._meta_label.add_css_class("csem-meta-fail")
            self._retry_btn.set_visible(True)


class InfoWindow(Gtk.Window):
    """Minimalist black security, contact key & RF diagnostics window."""

    def __init__(self, parent: Gtk.Window, transport: CSEMTransport, on_clear, on_delete_contact) -> None:
        super().__init__(transient_for=parent, modal=True, title="link & security.")
        self.set_default_size(360, 500)
        self.add_css_class("csem-root")
        self._transport = transport
        self._on_clear = on_clear
        self._on_delete = on_delete_contact

        root = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        self.set_child(root)

        hb = Adw.HeaderBar()
        t = Gtk.Label(label="link & security.")
        t.add_css_class("csem-brand")
        hb.set_title_widget(t)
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

        c = transport.active_contact
        body.append(
            self._make_card(
                f"contact: {c.name}",
                [
                    ("fingerprint", c.fingerprint),
                    ("cipher", "ChaCha20-Poly1305"),
                    ("nonce", "96-bit os.urandom"),
                    ("note", c.note or "—"),
                ],
            )
        )

        # Show copyable key hex button
        copy_btn = Gtk.Button(label="copy contact key hex")
        copy_btn.add_css_class("csem-pill-btn")
        copy_btn.connect("clicked", self._copy_key)
        body.append(copy_btn)
        self._copy_btn = copy_btn

        body.append(
            self._make_card(
                "radio & uart",
                [
                    ("port", f"{transport.port} @ {transport.baud}"),
                    ("phy", "433 MHz · SF7 · BW125"),
                    ("sync / crc", "0x12 · crc on"),
                    ("max frame", "236 B / 255 B fifo"),
                ],
            )
        )

        st = transport.stats()
        body.append(
            self._make_card(
                "counters",
                [
                    ("status", "connected" if transport.connected else "offline"),
                    ("tx / rx / ack", f"{st['tx']} / {st['rx']} / {st['acks']}"),
                    ("retries / bad", f"{st['retries']} / {st['bad_tag']}"),
                ],
            )
        )

        row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        reconn = Gtk.Button(label="reconnect")
        reconn.add_css_class("csem-pill-btn")
        reconn.set_hexpand(True)
        reconn.connect("clicked", lambda _b: (transport.connect(), self.close()))
        row.append(reconn)

        ping = Gtk.Button(label="send ping")
        ping.add_css_class("csem-primary-btn")
        ping.set_hexpand(True)
        ping.connect("clicked", lambda _b: (transport.send_text_async("ping"), self.close()))
        row.append(ping)
        body.append(row)

        clear = Gtk.Button(label="clear chat history")
        clear.add_css_class("csem-pill-btn")
        clear.connect("clicked", lambda _b: (self._on_clear(), self.close()))
        body.append(clear)

        if len(transport.list_contacts()) > 1:
            dele = Gtk.Button(label=f"delete contact ({c.name})")
            dele.add_css_class("csem-pill-btn")
            dele.connect("clicked", lambda _b: (self._on_delete(c.id), self.close()))
            body.append(dele)

    def _copy_key(self, _btn) -> None:
        disp = Gdk.Display.get_default()
        if disp:
            disp.get_clipboard().set(self._transport.active_contact.psk_hex)
            self._copy_btn.set_label("copied!")

    def _make_card(self, heading: str, rows) -> Gtk.Box:
        card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=5)
        card.add_css_class("csem-card")
        h = Gtk.Label(label=heading)
        h.set_xalign(0.0)
        h.add_css_class("csem-v")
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
            vl.add_css_class("csem-v")
            r.append(kl)
            r.append(vl)
            card.append(r)
        return card


class CSEMWindow(Adw.ApplicationWindow):
    def __init__(self, app: Adw.Application, port: str = DEFAULT_PORT) -> None:
        super().__init__(application=app, title="csem.")
        self.set_default_size(420, 740)
        self.add_css_class("csem-root")

        self._rows: Dict[int, MessageRow] = {}
        self.transport = CSEMTransport(
            port=port,
            baud=DEFAULT_BAUD,
            on_message=lambda m: GLib.idle_add(self._on_msg, m),
            on_status=lambda i, s, p: GLib.idle_add(self._on_status, i, s, p),
            on_connection=lambda ok, d: GLib.idle_add(self._on_conn, ok, d),
        )

        root = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        self.set_content(root)

        # Header
        hb = Adw.HeaderBar()
        self._contacts_btn = Gtk.Button.new_from_icon_name("system-users-symbolic")
        self._contacts_btn.set_tooltip_text("Contacts")
        self._contacts_btn.connect("clicked", self._toggle_contacts)
        hb.pack_start(self._contacts_btn)

        title_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        title_box.set_valign(Gtk.Align.CENTER)
        self._title_lbl = Gtk.Label(label="csem.")
        self._title_lbl.add_css_class("csem-brand")
        sub_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=4)
        sub_box.set_halign(Gtk.Align.CENTER)
        self._dot_lbl = Gtk.Label(label="●")
        self._dot_lbl.add_css_class("csem-dot-off")
        self._sub_lbl = Gtk.Label(label="connecting…")
        self._sub_lbl.add_css_class("csem-subtitle")
        sub_box.append(self._dot_lbl)
        sub_box.append(self._sub_lbl)
        title_box.append(self._title_lbl)
        title_box.append(sub_box)
        hb.set_title_widget(title_box)

        info_btn = Gtk.Button.new_from_icon_name("security-high-symbolic")
        info_btn.set_tooltip_text("Link & Security")
        info_btn.connect("clicked", self._open_info)
        hb.pack_end(info_btn)
        root.append(hb)

        # Offline banner
        self._banner = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        self._banner.add_css_class("csem-banner")
        self._banner_lbl = Gtk.Label(label="radio offline")
        self._banner_lbl.set_hexpand(True)
        self._banner_lbl.set_xalign(0.0)
        self._banner_lbl.set_wrap(True)
        banner_btn = Gtk.Button(label="retry")
        banner_btn.add_css_class("csem-pill-btn")
        banner_btn.connect("clicked", lambda _b: self.transport.connect())
        self._banner.append(self._banner_lbl)
        self._banner.append(banner_btn)
        self._banner.set_visible(False)
        root.append(self._banner)

        # Main stack: contacts | empty | chat
        self._stack = Gtk.Stack()
        self._stack.set_vexpand(True)
        root.append(self._stack)

        # Contacts view
        c_wrap = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        c_wrap.set_margin_start(14)
        c_wrap.set_margin_end(14)
        c_wrap.set_margin_top(14)
        c_wrap.set_margin_bottom(14)

        c_head = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        ch_lbl = Gtk.Label(label="contacts.")
        ch_lbl.set_xalign(0.0)
        ch_lbl.set_hexpand(True)
        ch_lbl.add_css_class("csem-brand")
        add_btn = Gtk.Button(label="+ add")
        add_btn.add_css_class("csem-primary-btn")
        add_btn.connect("clicked", self._open_add_contact)
        c_head.append(ch_lbl)
        c_head.append(add_btn)
        c_wrap.append(c_head)

        c_scroll = Gtk.ScrolledWindow()
        c_scroll.set_vexpand(True)
        self._contacts_list = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        c_scroll.set_child(self._contacts_list)
        c_wrap.append(c_scroll)
        self._stack.add_named(c_wrap, "contacts")

        # Empty chat state
        empty = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        empty.set_valign(Gtk.Align.CENTER)
        empty.set_halign(Gtk.Align.CENTER)
        e_title = Gtk.Label(label="csem.")
        e_title.add_css_class("csem-empty-title")
        self._empty_sub = Gtk.Label(label="")
        self._empty_sub.set_justify(Gtk.Justification.CENTER)
        self._empty_sub.add_css_class("csem-empty-sub")
        e_ping = Gtk.Button(label="send test ping")
        e_ping.add_css_class("csem-pill-btn")
        e_ping.set_halign(Gtk.Align.CENTER)
        e_ping.connect("clicked", lambda _b: self.transport.send_text_async("ping"))
        empty.append(e_title)
        empty.append(self._empty_sub)
        empty.append(e_ping)
        self._stack.add_named(empty, "empty")

        # Chat scroll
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
        self._composer = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        self._composer.add_css_class("csem-composer")

        img_btn = Gtk.Button.new_from_icon_name("image-x-generic-symbolic")
        img_btn.add_css_class("csem-btn-icon")
        img_btn.set_tooltip_text("Send compressed WebP image")
        img_btn.connect("clicked", self._pick_image)
        self._composer.append(img_btn)

        self._entry = Gtk.Entry()
        self._entry.set_placeholder_text("message…")
        self._entry.set_hexpand(True)
        self._entry.add_css_class("csem-entry")
        self._entry.connect("activate", self._send_text)
        self._composer.append(self._entry)

        send_btn = Gtk.Button.new_from_icon_name("mail-send-symbolic")
        send_btn.add_css_class("csem-btn-send")
        send_btn.set_tooltip_text("Send")
        send_btn.connect("clicked", self._send_text)
        self._composer.append(send_btn)
        root.append(self._composer)

        self._load_active_chat()
        self.transport.connect()
        self.connect("close-request", self._on_close)

    def _update_header(self) -> None:
        c = self.transport.active_contact
        self._title_lbl.set_label(c.name)
        status = "433 mhz" if self.transport.connected else "offline"
        self._sub_lbl.set_label(f"{status} · {c.fingerprint}")
        self._empty_sub.set_label(f"off-grid. encrypted.\n{c.name} · fp {c.fingerprint}")

    def _rebuild_contacts(self) -> None:
        child = self._contacts_list.get_first_child()
        while child:
            nxt = child.get_next_sibling()
            self._contacts_list.remove(child)
            child = nxt

        active_id = self.transport.active_contact.id
        for c in self.transport.list_contacts():
            preview, ts = self.transport.store.last_message_preview(c.id)
            btn = Gtk.Button()
            btn.add_css_class("csem-contact-row")
            if c.id == active_id:
                btn.add_css_class("csem-contact-active")
            box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
            top = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
            nm = Gtk.Label(label=f"{'● ' if c.id == active_id else ''}{c.name}")
            nm.set_xalign(0.0)
            nm.set_hexpand(True)
            nm.add_css_class("csem-v")
            fp = Gtk.Label(label=c.fingerprint)
            fp.add_css_class("csem-k")
            top.append(nm)
            top.append(fp)
            bot = Gtk.Label(label=f"{preview[:42]}{'  ' + _fmt_time(ts) if ts else ''}")
            bot.set_xalign(0.0)
            bot.set_ellipsize(3)
            bot.add_css_class("csem-k")
            box.append(top)
            box.append(bot)
            btn.set_child(box)
            btn.connect("clicked", lambda _b, cid=c.id: self._select_contact(cid))
            self._contacts_list.append(btn)

    def _toggle_contacts(self, _btn) -> None:
        if self._stack.get_visible_child_name() == "contacts":
            self._composer.set_visible(True)
            self._update_stack()
        else:
            self._rebuild_contacts()
            self._composer.set_visible(False)
            self._stack.set_visible_child_name("contacts")

    def _select_contact(self, contact_id: int) -> None:
        self.transport.select_contact(contact_id)
        self._composer.set_visible(True)
        self._load_active_chat()

    def _open_add_contact(self, _btn) -> None:
        def save(name: str, key_hex: str, note: str) -> None:
            c = self.transport.add_contact(name, key_hex, note)
            self.transport.select_contact(c.id)
            self._rebuild_contacts()
            self._composer.set_visible(True)
            self._load_active_chat()

        AddContactWindow(self, save).present()

    def _delete_contact(self, contact_id: int) -> None:
        self.transport.delete_contact(contact_id)
        self._composer.set_visible(True)
        self._load_active_chat()

    def _load_active_chat(self) -> None:
        for row in list(self._rows.values()):
            self._msg_list.remove(row)
        self._rows.clear()

        cid = self.transport.active_contact.id
        for msg in self.transport.store.load_messages(cid):
            self._append_row(msg, scroll=False)
        self._update_header()
        self._update_stack()
        GLib.idle_add(self._scroll_bottom)

    def _update_stack(self) -> None:
        self._stack.set_visible_child_name("chat" if self._rows else "empty")

    def _scroll_bottom(self) -> bool:
        adj = self._scroll.get_vadjustment()
        adj.set_value(adj.get_upper())
        return False

    def _view_image(self, path: str, caption: str) -> None:
        ImageViewerWindow(self, path, caption).present()

    def _append_row(self, msg: ChatMessage, scroll: bool = True) -> None:
        row = MessageRow(msg, on_retry=self.transport.retry_message_async, on_view_image=self._view_image)
        self._rows[msg.db_id] = row
        self._msg_list.append(row)
        if self._stack.get_visible_child_name() != "contacts":
            self._update_stack()
        if scroll:
            GLib.timeout_add(60, self._scroll_bottom)

    def _on_msg(self, msg: ChatMessage) -> bool:
        if msg.contact_id == self.transport.active_contact.id:
            self._append_row(msg, scroll=True)
        elif self._stack.get_visible_child_name() == "contacts":
            self._rebuild_contacts()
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
            self._banner.set_visible(False)
        else:
            self._dot_lbl.add_css_class("csem-dot-off")
            self._banner_lbl.set_label(f"offline: {detail}")
            self._banner.set_visible(True)
        self._update_header()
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
            dlg.set_title("Choose image")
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
        InfoWindow(self, self.transport, on_clear=self._clear_history, on_delete_contact=self._delete_contact).present()

    def _clear_history(self) -> None:
        self.transport.store.clear_messages(self.transport.active_contact.id)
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
