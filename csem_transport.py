"""
CSEM Multi-Contact Transport & Local SQLite History Layer.

Wraps lora_core.py + pyserial UART0 (/dev/ttyAMA0) with:
  - Offline SQLite contacts table (each contact has its own 32-byte ChaCha20-Poly1305 key)
  - Offline SQLite messages table scoped per contact (auto-migrates legacy rows!)
  - Multi-key incoming decryption (matches packets to the right contact automatically)
  - Thread-safe framing, Stop-and-Wait ACK/NACK retries & duplicate deduplication
  - Adaptive WebP image compression & live per-chunk progress callbacks
"""

from __future__ import annotations

import os
import sqlite3
import threading
import time
from collections import defaultdict
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Dict, List, Optional, Set, Tuple

import serial

from lora_core import (
    CHUNK_SIZE,
    CSEMCodec,
    DecodedPacket,
    PKT_ACK,
    PKT_DATA_IMG,
    PKT_DATA_TEXT,
    PKT_NACK,
    UART_SYNC_1,
    UART_SYNC_2,
    chunk_bytes,
    compress_image_to_webp,
    wrap_uart_frame,
)

DEFAULT_PORT = "/dev/ttyAMA0"
DEFAULT_BAUD = 115200
DEFAULT_KEY_FILE = Path.home() / ".csem_key"
DEFAULT_DATA_DIR = Path.home() / ".local" / "share" / "csem"
DEFAULT_IMG_DIR = DEFAULT_DATA_DIR / "images"
DEFAULT_DB_PATH = DEFAULT_DATA_DIR / "history.db"

UART_INTER_BYTE_TIMEOUT_S = 1.5
ACK_TIMEOUT_S = 4.0
MAX_RETRIES = 5


@dataclass
class Contact:
    id: int
    name: str
    psk_hex: str
    fingerprint: str
    note: str
    created_at: float


@dataclass
class ChatMessage:
    db_id: int
    contact_id: int
    msg_id: int
    direction: str      # "in" | "out"
    kind: str           # "text" | "image"
    body: str
    image_path: str
    status: str         # "sending" | "sent" | "failed" | "received"
    progress: str
    timestamp: float


@dataclass
class _Reassembly:
    contact_id: int
    pkt_type: int
    total_chunks: int
    chunks: Dict[int, bytes] = field(default_factory=dict)


class HistoryStore:
    """Offline SQLite store for CSEM contacts and per-contact messages."""

    def __init__(self, db_path: Path = DEFAULT_DB_PATH) -> None:
        self.db_path = db_path
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        self._conn = sqlite3.connect(str(self.db_path), check_same_thread=False)
        self._init_schema()

    def _init_schema(self) -> None:
        with self._lock:
            self._conn.execute(
                """
                CREATE TABLE IF NOT EXISTS contacts (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    name TEXT NOT NULL,
                    psk_hex TEXT NOT NULL,
                    fingerprint TEXT NOT NULL,
                    note TEXT NOT NULL DEFAULT '',
                    created_at REAL NOT NULL
                )
                """
            )
            self._conn.execute(
                """
                CREATE TABLE IF NOT EXISTS messages (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    contact_id INTEGER NOT NULL DEFAULT 1,
                    msg_id INTEGER NOT NULL,
                    direction TEXT NOT NULL,
                    kind TEXT NOT NULL,
                    body TEXT NOT NULL,
                    image_path TEXT NOT NULL DEFAULT '',
                    status TEXT NOT NULL,
                    progress TEXT NOT NULL DEFAULT '',
                    timestamp REAL NOT NULL
                )
                """
            )
            # Safe migration for existing v1 databases missing contact_id
            cols = {
                row[1]
                for row in self._conn.execute("PRAGMA table_info(messages)").fetchall()
            }
            if "contact_id" not in cols:
                self._conn.execute(
                    "ALTER TABLE messages ADD COLUMN contact_id INTEGER NOT NULL DEFAULT 1"
                )
            self._conn.commit()

    def ensure_default_contact(self, key_file: Path = DEFAULT_KEY_FILE) -> Contact:
        contacts = self.list_contacts()
        if contacts:
            return contacts[0]

        env_hex = os.environ.get("CSEM_PSK_HEX")
        if env_hex:
            key = CSEMCodec.key_from_hex(env_hex)
        elif key_file.is_file():
            key = CSEMCodec.key_from_hex(key_file.read_text(encoding="utf-8"))
        else:
            key = CSEMCodec.generate_key()
            key_file.parent.mkdir(parents=True, exist_ok=True)
            key_file.write_text(key.hex() + "\n", encoding="utf-8")
            try:
                os.chmod(key_file, 0o600)
            except OSError:
                pass

        return self.add_contact("Peer 01", key.hex(), "Primary device")

    def list_contacts(self) -> List[Contact]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT id, name, psk_hex, fingerprint, note, created_at FROM contacts ORDER BY id ASC"
            ).fetchall()
        return [Contact(*r) for r in rows]

    def add_contact(self, name: str, psk_hex: str, note: str = "") -> Contact:
        key = CSEMCodec.key_from_hex(psk_hex)
        fp = CSEMCodec(key).fingerprint
        clean_hex = key.hex()
        ts = time.time()
        with self._lock:
            cur = self._conn.execute(
                """
                INSERT INTO contacts (name, psk_hex, fingerprint, note, created_at)
                VALUES (?, ?, ?, ?, ?)
                """,
                (name.strip() or "Unnamed", clean_hex, fp, note.strip(), ts),
            )
            self._conn.commit()
            cid = int(cur.lastrowid)
        return Contact(cid, name.strip() or "Unnamed", clean_hex, fp, note.strip(), ts)

    def delete_contact(self, contact_id: int) -> None:
        with self._lock:
            self._conn.execute("DELETE FROM messages WHERE contact_id = ?", (contact_id,))
            self._conn.execute("DELETE FROM contacts WHERE id = ?", (contact_id,))
            self._conn.commit()

    def last_message_preview(self, contact_id: int) -> Tuple[str, float]:
        with self._lock:
            row = self._conn.execute(
                """
                SELECT kind, body, timestamp FROM messages
                WHERE contact_id = ?
                ORDER BY id DESC LIMIT 1
                """,
                (contact_id,),
            ).fetchone()
        if not row:
            return ("No messages yet", 0.0)
        kind, body, ts = row
        preview = f"[image] {body}" if kind == "image" else body
        return (preview, float(ts))

    def load_messages(self, contact_id: int, limit: int = 300) -> List[ChatMessage]:
        with self._lock:
            rows = self._conn.execute(
                """
                SELECT id, contact_id, msg_id, direction, kind, body, image_path, status, progress, timestamp
                FROM messages
                WHERE contact_id = ?
                ORDER BY id DESC
                LIMIT ?
                """,
                (contact_id, limit),
            ).fetchall()
        rows.reverse()
        return [ChatMessage(*r) for r in rows]

    def add_message(
        self,
        contact_id: int,
        msg_id: int,
        direction: str,
        kind: str,
        body: str,
        status: str,
        image_path: str = "",
        progress: str = "",
        timestamp: Optional[float] = None,
    ) -> ChatMessage:
        ts = timestamp if timestamp is not None else time.time()
        with self._lock:
            cur = self._conn.execute(
                """
                INSERT INTO messages (contact_id, msg_id, direction, kind, body, image_path, status, progress, timestamp)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (contact_id, msg_id, direction, kind, body, image_path, status, progress, ts),
            )
            self._conn.commit()
            row_id = int(cur.lastrowid)
        return ChatMessage(row_id, contact_id, msg_id, direction, kind, body, image_path, status, progress, ts)

    def update_status(self, db_id: int, status: str, progress: str = "") -> None:
        with self._lock:
            self._conn.execute(
                "UPDATE messages SET status = ?, progress = ? WHERE id = ?",
                (status, progress, db_id),
            )
            self._conn.commit()

    def clear_messages(self, contact_id: int) -> None:
        with self._lock:
            self._conn.execute("DELETE FROM messages WHERE contact_id = ?", (contact_id,))
            self._conn.commit()

    def close(self) -> None:
        with self._lock:
            self._conn.close()


class CSEMTransport:
    """Thread-safe UART0 + LoRa multi-contact encrypted transport engine."""

    def __init__(
        self,
        port: str = DEFAULT_PORT,
        baud: int = DEFAULT_BAUD,
        key_file: Path = DEFAULT_KEY_FILE,
        img_dir: Path = DEFAULT_IMG_DIR,
        store: Optional[HistoryStore] = None,
        on_message: Optional[Callable[[ChatMessage], None]] = None,
        on_status: Optional[Callable[[int, str, str], None]] = None,
        on_connection: Optional[Callable[[bool, str], None]] = None,
        on_stats: Optional[Callable[[Dict[str, int]], None]] = None,
    ) -> None:
        self.port = port
        self.baud = baud
        self.key_file = key_file
        self.img_dir = img_dir
        self.img_dir.mkdir(parents=True, exist_ok=True)
        self.store = store or HistoryStore()

        self.on_message = on_message
        self.on_status = on_status
        self.on_connection = on_connection
        self.on_stats = on_stats

        self._codecs: Dict[int, CSEMCodec] = {}
        self.active_contact: Contact = self.store.ensure_default_contact(self.key_file)
        self._reload_codecs()

        self.connected = False
        self.last_error = ""

        self._ser: Optional[serial.Serial] = None
        self._stop_event = threading.Event()
        self._tx_lock = threading.Lock()
        self._ack_cond = threading.Condition()
        self._ack_events: Dict[Tuple[int, int, int], int] = {}
        self._reassembly: Dict[Tuple[int, int], _Reassembly] = {}
        self._seen_chunks: Dict[Tuple[int, int], Set[int]] = defaultdict(set)
        self._rx_thread: Optional[threading.Thread] = None
        self._next_msg_id = int.from_bytes(os.urandom(2), "big")

        self.tx_packets = 0
        self.rx_packets = 0
        self.ack_received = 0
        self.retries_total = 0
        self.decrypt_failures = 0

    def _reload_codecs(self) -> None:
        codecs: Dict[int, CSEMCodec] = {}
        for c in self.store.list_contacts():
            try:
                codecs[c.id] = CSEMCodec(CSEMCodec.key_from_hex(c.psk_hex))
            except Exception:
                pass
        self._codecs = codecs

    @property
    def fingerprint(self) -> str:
        return self.active_contact.fingerprint

    def list_contacts(self) -> List[Contact]:
        return self.store.list_contacts()

    def select_contact(self, contact_id: int) -> Optional[Contact]:
        for c in self.store.list_contacts():
            if c.id == contact_id:
                self.active_contact = c
                return c
        return None

    def add_contact(self, name: str, psk_hex: str, note: str = "") -> Contact:
        c = self.store.add_contact(name, psk_hex, note)
        self._reload_codecs()
        return c

    def delete_contact(self, contact_id: int) -> Optional[Contact]:
        contacts = self.store.list_contacts()
        if len(contacts) <= 1:
            return self.active_contact
        self.store.delete_contact(contact_id)
        self._reload_codecs()
        remaining = self.store.list_contacts()
        if self.active_contact.id == contact_id and remaining:
            self.active_contact = remaining[0]
        return self.active_contact

    def stats(self) -> Dict[str, int]:
        return {
            "tx": self.tx_packets,
            "rx": self.rx_packets,
            "acks": self.ack_received,
            "retries": self.retries_total,
            "bad_tag": self.decrypt_failures,
        }

    def _emit_stats(self) -> None:
        if self.on_stats:
            self.on_stats(self.stats())

    def _emit_conn(self, ok: bool, detail: str) -> None:
        self.connected = ok
        self.last_error = "" if ok else detail
        if self.on_connection:
            self.on_connection(ok, detail)

    def _emit_status(self, db_id: int, status: str, progress: str = "") -> None:
        self.store.update_status(db_id, status, progress)
        if self.on_status:
            self.on_status(db_id, status, progress)

    def connect(self, port: Optional[str] = None) -> bool:
        self.disconnect()
        if port:
            self.port = port
        try:
            self._ser = serial.Serial(
                port=self.port,
                baudrate=self.baud,
                bytesize=serial.EIGHTBITS,
                parity=serial.PARITY_NONE,
                stopbits=serial.STOPBITS_ONE,
                timeout=0.3,
                write_timeout=2.0,
            )
        except Exception as exc:
            self._ser = None
            self._emit_conn(False, str(exc))
            return False

        self._stop_event.clear()
        self._rx_thread = threading.Thread(target=self._rx_loop, name="csem-rx", daemon=True)
        self._rx_thread.start()
        self._emit_conn(True, f"{self.port} @ {self.baud}")
        return True

    def disconnect(self) -> None:
        self._stop_event.set()
        if self._rx_thread and self._rx_thread.is_alive():
            self._rx_thread.join(timeout=1.2)
        self._rx_thread = None
        if self._ser:
            try:
                self._ser.close()
            except Exception:
                pass
            self._ser = None
        if self.connected:
            self._emit_conn(False, "Disconnected")

    def close(self) -> None:
        self.disconnect()
        self.store.close()

    def _alloc_msg_id(self) -> int:
        self._next_msg_id = (self._next_msg_id + 1) & 0xFFFF
        return self._next_msg_id

    def _write_frame(self, lora_payload: bytes) -> bool:
        if not self._ser or not self._ser.is_open:
            return False
        frame = wrap_uart_frame(lora_payload)
        try:
            with self._tx_lock:
                self._ser.write(frame)
                self._ser.flush()
            self.tx_packets += 1
            self._emit_stats()
            return True
        except serial.SerialException as exc:
            self._emit_conn(False, f"UART write error: {exc}")
            return False

    def _read_exact(self, n: int, deadline: float) -> Optional[bytes]:
        buf = bytearray()
        while len(buf) < n and not self._stop_event.is_set() and self._ser:
            if time.monotonic() > deadline:
                return None
            chunk = self._ser.read(n - len(buf))
            if chunk:
                buf.extend(chunk)
        return bytes(buf) if len(buf) == n else None

    def _read_next_frame(self) -> Optional[bytes]:
        while not self._stop_event.is_set() and self._ser:
            b1 = self._ser.read(1)
            if not b1 or b1[0] != UART_SYNC_1:
                continue
            b2 = self._read_exact(1, time.monotonic() + UART_INTER_BYTE_TIMEOUT_S)
            if not b2 or b2[0] != UART_SYNC_2:
                continue
            len_b = self._read_exact(1, time.monotonic() + UART_INTER_BYTE_TIMEOUT_S)
            if not len_b or len_b[0] == 0:
                continue
            payload = self._read_exact(len_b[0], time.monotonic() + UART_INTER_BYTE_TIMEOUT_S)
            if payload is not None:
                return payload
        return None

    def _try_decrypt_any(self, raw: bytes) -> Tuple[Optional[int], Optional[DecodedPacket]]:
        # Try active contact first for fastest common path
        active_id = self.active_contact.id
        active_codec = self._codecs.get(active_id)
        if active_codec:
            pkt = active_codec.decode_packet(raw)
            if pkt is not None:
                return active_id, pkt
        for cid, codec in list(self._codecs.items()):
            if cid == active_id:
                continue
            pkt = codec.decode_packet(raw)
            if pkt is not None:
                return cid, pkt
        return None, None

    def _rx_loop(self) -> None:
        while not self._stop_event.is_set():
            try:
                raw = self._read_next_frame()
                if raw is None:
                    continue
                cid, pkt = self._try_decrypt_any(raw)
                if pkt is None or cid is None:
                    self.decrypt_failures += 1
                    self._emit_stats()
                    continue
                self.rx_packets += 1
                self._emit_stats()
                self._handle_packet(cid, pkt)
            except serial.SerialException as exc:
                self._emit_conn(False, f"UART read error: {exc}")
                break
            except Exception:
                time.sleep(0.2)

    def _handle_packet(self, contact_id: int, pkt: DecodedPacket) -> None:
        codec = self._codecs.get(contact_id)
        if not codec:
            return

        if pkt.pkt_type in (PKT_ACK, PKT_NACK):
            with self._ack_cond:
                self._ack_events[(contact_id, pkt.msg_id, pkt.chunk_idx)] = pkt.pkt_type
                if pkt.pkt_type == PKT_ACK:
                    self.ack_received += 1
                self._ack_cond.notify_all()
            self._emit_stats()
            return

        # Always ACK valid data chunks
        self._write_frame(codec.encode_ack(pkt.msg_id, pkt.chunk_idx, nack=False))

        rkey = (contact_id, pkt.msg_id)
        if pkt.chunk_idx in self._seen_chunks[rkey]:
            return
        self._seen_chunks[rkey].add(pkt.chunk_idx)

        buf = self._reassembly.get(rkey)
        if buf is None:
            buf = _Reassembly(contact_id=contact_id, pkt_type=pkt.pkt_type, total_chunks=pkt.total_chunks)
            self._reassembly[rkey] = buf
        buf.chunks[pkt.chunk_idx] = pkt.data

        if len(buf.chunks) < buf.total_chunks:
            return

        full = b"".join(buf.chunks[i] for i in range(buf.total_chunks))
        del self._reassembly[rkey]
        if len(self._seen_chunks) > 128:
            del self._seen_chunks[next(iter(self._seen_chunks))]

        if buf.pkt_type == PKT_DATA_TEXT:
            text = full.decode("utf-8", errors="replace")
            msg = self.store.add_message(contact_id, pkt.msg_id, "in", "text", text, "received")
        else:
            ts = time.strftime("%Y%m%d_%H%M%S")
            out_path = self.img_dir / f"rx_{ts}_{pkt.msg_id}.webp"
            out_path.write_bytes(full)
            caption = f"webp · {len(full) / 1024:.1f} kb"
            msg = self.store.add_message(
                contact_id, pkt.msg_id, "in", "image", caption, "received", image_path=str(out_path)
            )

        if self.on_message:
            self.on_message(msg)

    def _send_chunk(
        self, db_id: int, contact_id: int, pkt_type: int, msg_id: int, idx: int, total: int, data: bytes
    ) -> bool:
        codec = self._codecs.get(contact_id)
        if not codec:
            return False
        key = (contact_id, msg_id, idx)
        for attempt in range(1, MAX_RETRIES + 1):
            with self._ack_cond:
                self._ack_events.pop(key, None)

            prog = f"{idx + 1}/{total}" if total > 1 else ""
            if attempt > 1:
                prog = f"{prog} · r{attempt - 1}".strip(" ·")
            self._emit_status(db_id, "sending", prog)

            payload = codec.encode_data_chunk(pkt_type, msg_id, idx, total, data)
            if not self._write_frame(payload):
                return False

            deadline = time.monotonic() + ACK_TIMEOUT_S
            with self._ack_cond:
                while key not in self._ack_events and not self._stop_event.is_set():
                    rem = deadline - time.monotonic()
                    if rem <= 0:
                        break
                    self._ack_cond.wait(timeout=rem)
                result = self._ack_events.pop(key, None)

            if result == PKT_ACK:
                return True

            if attempt < MAX_RETRIES:
                self.retries_total += 1
                self._emit_stats()
        return False

    def send_text_async(self, text: str) -> Optional[ChatMessage]:
        clean = text.strip()
        if not clean:
            return None
        cid = self.active_contact.id
        msg_id = self._alloc_msg_id()
        msg = self.store.add_message(cid, msg_id, "out", "text", clean, "sending")
        if self.on_message:
            self.on_message(msg)

        def worker() -> None:
            if not self.connected:
                self._emit_status(msg.db_id, "failed", "offline")
                return
            chunks = chunk_bytes(clean.encode("utf-8"), CHUNK_SIZE)
            for idx, c in enumerate(chunks):
                if not self._send_chunk(msg.db_id, cid, PKT_DATA_TEXT, msg_id, idx, len(chunks), c):
                    self._emit_status(msg.db_id, "failed", "no ack")
                    return
            self._emit_status(msg.db_id, "sent", "")

        threading.Thread(target=worker, daemon=True).start()
        return msg

    def send_image_async(self, image_path: str) -> Optional[ChatMessage]:
        src = Path(image_path)
        if not src.is_file():
            return None
        cid = self.active_contact.id
        msg_id = self._alloc_msg_id()
        try:
            webp_bytes, (w, h), q = compress_image_to_webp(str(src))
        except Exception as exc:
            msg = self.store.add_message(cid, msg_id, "out", "image", f"error: {exc}", "failed")
            if self.on_message:
                self.on_message(msg)
            return msg

        ts = time.strftime("%Y%m%d_%H%M%S")
        local_copy = self.img_dir / f"tx_{ts}_{msg_id}.webp"
        local_copy.write_bytes(webp_bytes)

        chunks = chunk_bytes(webp_bytes, CHUNK_SIZE)
        caption = f"{w}×{h} webp · q{q} · {len(webp_bytes)/1024:.1f} kb"
        msg = self.store.add_message(
            cid,
            msg_id,
            "out",
            "image",
            caption,
            "sending",
            image_path=str(local_copy),
            progress=f"0/{len(chunks)}",
        )
        if self.on_message:
            self.on_message(msg)

        def worker() -> None:
            if not self.connected:
                self._emit_status(msg.db_id, "failed", "offline")
                return
            for idx, c in enumerate(chunks):
                if not self._send_chunk(msg.db_id, cid, PKT_DATA_IMG, msg_id, idx, len(chunks), c):
                    self._emit_status(msg.db_id, "failed", f"c{idx + 1}/{len(chunks)}")
                    return
            self._emit_status(msg.db_id, "sent", "")

        threading.Thread(target=worker, daemon=True).start()
        return msg

    def retry_message_async(self, msg: ChatMessage) -> None:
        if msg.direction != "out":
            return
        if not self.connected:
            self._emit_status(msg.db_id, "failed", "offline")
            return

        def worker() -> None:
            self._emit_status(msg.db_id, "sending", "retry")
            if msg.kind == "text":
                data = msg.body.encode("utf-8")
                pkt_type = PKT_DATA_TEXT
            elif msg.image_path and Path(msg.image_path).is_file():
                data = Path(msg.image_path).read_bytes()
                pkt_type = PKT_DATA_IMG
            else:
                self._emit_status(msg.db_id, "failed", "missing")
                return
            chunks = chunk_bytes(data, CHUNK_SIZE)
            for idx, c in enumerate(chunks):
                if not self._send_chunk(msg.db_id, msg.contact_id, pkt_type, msg.msg_id, idx, len(chunks), c):
                    self._emit_status(msg.db_id, "failed", "no ack")
                    return
            self._emit_status(msg.db_id, "sent", "")

        threading.Thread(target=worker, daemon=True).start()
