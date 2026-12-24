#!/usr/bin/env python3
"""
CSEM Terminal Chat Client for Raspberry Pi CM5 (postmarketOS).

Connects to the ESP32-S3 N8R8 LoRa bridge over /dev/ttyAMA0 at 115200 baud
(CM5 40-pin header Pin 8 TXD / Pin 10 RXD = RP1 UART0, enabled via dtparam=uart0=on).
Does NOT touch /dev/ttyAMA10 (3-pin debug console) or /dev/ttyUSB1-3 (SIM7600G-H modem).

Usage:
  1. Generate a shared 32-byte key once:
       python3 csem_app.py --gen-key
     (Saves to ~/.csem_key with 0600 permissions and prints hex to copy to Android)

  2. Start chat on CM5:
       python3 csem_app.py
     (Or override port: python3 csem_app.py --port /dev/ttyAMA0)

Commands inside chat:
  <any message>    Send encrypted text message
  /img <path>      Compress image to WebP and send in ~200B chunks
  /ping            Send a short encrypted ping message
  /status          Show UART port, key fingerprint, and link stats
  /quit            Exit cleanly
"""

from __future__ import annotations

import argparse
import os
import sys
import threading
import time
from collections import defaultdict
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, Optional, Set, Tuple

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

# ── Default Settings (tuned for SF7/125kHz + loose breadboard wires) ─────────
DEFAULT_PORT = "/dev/ttyAMA0"
DEFAULT_BAUD = 115200
DEFAULT_KEY_FILE = Path.home() / ".csem_key"
DEFAULT_IMG_DIR = Path("./received_images")

UART_INTER_BYTE_TIMEOUT_S = 1.5
ACK_TIMEOUT_S = 4.0       # ~0.4s TX + decode + ~0.1s ACK + jumper jitter margin
MAX_RETRIES = 5


@dataclass
class ReassemblyBuffer:
    pkt_type: int
    total_chunks: int
    chunks: Dict[int, bytes] = field(default_factory=dict)
    created_at: float = field(default_factory=time.monotonic)


class CSEMClient:
    def __init__(
        self,
        port: str,
        baud: int,
        codec: CSEMCodec,
        img_dir: Path = DEFAULT_IMG_DIR,
        ack_timeout: float = ACK_TIMEOUT_S,
        max_retries: int = MAX_RETRIES,
    ) -> None:
        self.port = port
        self.baud = baud
        self.codec = codec
        self.img_dir = img_dir
        self.ack_timeout = ack_timeout
        self.max_retries = max_retries

        self.img_dir.mkdir(parents=True, exist_ok=True)
        self._stop_event = threading.Event()
        self._tx_lock = threading.Lock()
        self._ack_cond = threading.Condition()
        self._ack_events: Dict[Tuple[int, int], int] = {}  # (msg_id, chunk_idx) -> PKT_ACK/PKT_NACK
        self._reassembly: Dict[int, ReassemblyBuffer] = {}
        self._seen_chunks: Dict[int, Set[int]] = defaultdict(set)
        self._next_msg_id = int.from_bytes(os.urandom(2), "big")

        # Stats
        self.tx_packets = 0
        self.rx_packets = 0
        self.ack_received = 0
        self.retries_total = 0
        self.decrypt_failures = 0

        self.ser = serial.Serial(
            port=self.port,
            baudrate=self.baud,
            bytesize=serial.EIGHTBITS,
            parity=serial.PARITY_NONE,
            stopbits=serial.STOPBITS_ONE,
            timeout=0.3,
            write_timeout=2.0,
        )
        self._rx_thread = threading.Thread(target=self._rx_loop, name="csem-rx", daemon=True)

    def start(self) -> None:
        self._rx_thread.start()

    def close(self) -> None:
        self._stop_event.set()
        if self._rx_thread.is_alive():
            self._rx_thread.join(timeout=1.5)
        try:
            self.ser.close()
        except Exception:
            pass

    def _alloc_msg_id(self) -> int:
        self._next_msg_id = (self._next_msg_id + 1) & 0xFFFF
        return self._next_msg_id

    def _write_frame(self, lora_payload: bytes) -> bool:
        frame = wrap_uart_frame(lora_payload)
        try:
            with self._tx_lock:
                self.ser.write(frame)
                self.ser.flush()
            self.tx_packets += 1
            return True
        except serial.SerialException as exc:
            print(f"\n[UART ERROR] Write failed (check loose jumper wires): {exc}")
            return False

    def _read_exact(self, n: int, deadline: float) -> Optional[bytes]:
        buf = bytearray()
        while len(buf) < n and not self._stop_event.is_set():
            if time.monotonic() > deadline:
                return None
            chunk = self.ser.read(n - len(buf))
            if chunk:
                buf.extend(chunk)
        return bytes(buf) if len(buf) == n else None

    def _read_next_frame(self) -> Optional[bytes]:
        """Read one [0xAA, 0x55, len, ...payload...] frame from UART1."""
        while not self._stop_event.is_set():
            b1 = self.ser.read(1)
            if not b1:
                continue
            if b1[0] != UART_SYNC_1:
                continue

            deadline = time.monotonic() + UART_INTER_BYTE_TIMEOUT_S
            b2 = self._read_exact(1, deadline)
            if not b2:
                continue
            if b2[0] != UART_SYNC_2:
                continue

            length_b = self._read_exact(1, time.monotonic() + UART_INTER_BYTE_TIMEOUT_S)
            if not length_b or length_b[0] == 0:
                continue

            length = length_b[0]
            payload = self._read_exact(length, time.monotonic() + UART_INTER_BYTE_TIMEOUT_S)
            if payload is not None:
                return payload
        return None

    def _rx_loop(self) -> None:
        while not self._stop_event.is_set():
            try:
                raw = self._read_next_frame()
                if raw is None:
                    continue
                pkt = self.codec.decode_packet(raw)
                if pkt is None:
                    self.decrypt_failures += 1
                    print(
                        f"\n[RX] Ignored {len(raw)}B packet (bad key, corrupted frame, or non-CSEM)"
                    )
                    print("> ", end="", flush=True)
                    continue

                self.rx_packets += 1
                self._handle_packet(pkt)
            except serial.SerialException as exc:
                print(f"\n[UART ERROR] Read failed (check loose jumper wires): {exc}")
                time.sleep(0.5)
            except Exception as exc:
                print(f"\n[RX ERROR] {exc}")

    def _handle_packet(self, pkt: DecodedPacket) -> None:
        if pkt.pkt_type in (PKT_ACK, PKT_NACK):
            with self._ack_cond:
                self._ack_events[(pkt.msg_id, pkt.chunk_idx)] = pkt.pkt_type
                if pkt.pkt_type == PKT_ACK:
                    self.ack_received += 1
                self._ack_cond.notify_all()
            return

        # DATA_TEXT or DATA_IMG: immediately reply with encrypted ACK
        ack_payload = self.codec.encode_ack(pkt.msg_id, pkt.chunk_idx, nack=False)
        self._write_frame(ack_payload)

        # Deduplicate retried chunks (still ACK'd above so sender stops retrying)
        if pkt.chunk_idx in self._seen_chunks[pkt.msg_id]:
            return
        self._seen_chunks[pkt.msg_id].add(pkt.chunk_idx)

        # Reassemble multi-chunk message
        buf = self._reassembly.get(pkt.msg_id)
        if buf is None:
            buf = ReassemblyBuffer(pkt_type=pkt.pkt_type, total_chunks=pkt.total_chunks)
            self._reassembly[pkt.msg_id] = buf
        buf.chunks[pkt.chunk_idx] = pkt.data

        if buf.pkt_type == PKT_DATA_IMG and len(buf.chunks) < buf.total_chunks:
            print(
                f"\n[IMG RX] msg #{pkt.msg_id}: chunk {len(buf.chunks)}/{buf.total_chunks}",
                end="",
            )
            print("\n> ", end="", flush=True)
            return

        if len(buf.chunks) < buf.total_chunks:
            return

        # Complete message!
        full_bytes = b"".join(buf.chunks[i] for i in range(buf.total_chunks))
        del self._reassembly[pkt.msg_id]
        # Prune old seen-chunk sets to keep memory bounded
        if len(self._seen_chunks) > 64:
            oldest = next(iter(self._seen_chunks))
            del self._seen_chunks[oldest]

        if buf.pkt_type == PKT_DATA_TEXT:
            text = full_bytes.decode("utf-8", errors="replace")
            print(f"\n[PEER] {text}")
        else:
            ts = time.strftime("%Y%m%d_%H%M%S")
            out_path = self.img_dir / f"csem_{ts}_{pkt.msg_id}.webp"
            out_path.write_bytes(full_bytes)
            print(f"\n[PEER IMAGE] Saved {len(full_bytes)} bytes -> {out_path}")
        print("> ", end="", flush=True)

    def _send_chunk_stop_and_wait(
        self, pkt_type: int, msg_id: int, chunk_idx: int, total_chunks: int, data: bytes
    ) -> bool:
        key = (msg_id, chunk_idx)
        for attempt in range(1, self.max_retries + 1):
            with self._ack_cond:
                self._ack_events.pop(key, None)

            payload = self.codec.encode_data_chunk(
                pkt_type, msg_id, chunk_idx, total_chunks, data
            )
            if not self._write_frame(payload):
                time.sleep(0.5)
                continue

            deadline = time.monotonic() + self.ack_timeout
            with self._ack_cond:
                while key not in self._ack_events:
                    remaining = deadline - time.monotonic()
                    if remaining <= 0:
                        break
                    self._ack_cond.wait(timeout=remaining)
                result = self._ack_events.pop(key, None)

            if result == PKT_ACK:
                return True

            self.retries_total += 1
            reason = "NACK" if result == PKT_NACK else "timeout"
            if attempt < self.max_retries:
                print(
                    f"  [retry {attempt}/{self.max_retries - 1}] "
                    f"chunk {chunk_idx + 1}/{total_chunks} ({reason})..."
                )
        return False

    def send_text(self, text: str) -> bool:
        raw = text.encode("utf-8")
        chunks = chunk_bytes(raw, CHUNK_SIZE)
        msg_id = self._alloc_msg_id()
        for idx, c in enumerate(chunks):
            if not self._send_chunk_stop_and_wait(PKT_DATA_TEXT, msg_id, idx, len(chunks), c):
                print(f"[TX FAILED] No ACK for chunk {idx + 1}/{len(chunks)} (msg #{msg_id})")
                return False
        print(f"[SENT] msg #{msg_id} ({len(raw)}B, {len(chunks)} chunk(s)) — ACK'd")
        return True

    def send_image(self, path_str: str) -> bool:
        path = Path(path_str).expanduser()
        if not path.is_file():
            print(f"[ERROR] File not found: {path}")
            return False

        try:
            webp_bytes, (w, h), q = compress_image_to_webp(str(path))
        except ImportError:
            print("[ERROR] Pillow not installed. On postmarketOS run: sudo apk add py3-pillow")
            return False
        except Exception as exc:
            print(f"[ERROR] Image compression failed: {exc}")
            return False

        chunks = chunk_bytes(webp_bytes, CHUNK_SIZE)
        msg_id = self._alloc_msg_id()
        est_s = len(chunks) * 0.65
        print(
            f"[IMG TX] {path.name} -> {w}x{h} WebP Q{q} | "
            f"{len(webp_bytes)}B in {len(chunks)} chunks (~{est_s:.0f}s min at SF7)"
        )
        for idx, c in enumerate(chunks):
            if not self._send_chunk_stop_and_wait(PKT_DATA_IMG, msg_id, idx, len(chunks), c):
                print(f"[IMG FAILED] Stopped at chunk {idx + 1}/{len(chunks)}")
                return False
            print(f"  sent chunk {idx + 1}/{len(chunks)}")
        print(f"[IMG SENT] msg #{msg_id} complete — all chunks ACK'd")
        return True

    def print_status(self) -> None:
        print(
            f"Port: {self.port} @ {self.baud} | Key FP: {self.codec.fingerprint} | "
            f"TX: {self.tx_packets} | RX: {self.rx_packets} | "
            f"ACKs: {self.ack_received} | Retries: {self.retries_total} | "
            f"BadTag: {self.decrypt_failures}"
        )


def load_or_create_key(key_file: Path, gen_only: bool = False) -> bytes:
    if gen_only:
        key = CSEMCodec.generate_key()
        key_file.write_text(key.hex() + "\n", encoding="utf-8")
        try:
            os.chmod(key_file, 0o600)
        except OSError:
            pass
        print(f"Generated new 32-byte CSEM key -> {key_file}")
        print(f"Key hex (copy to Android): {key.hex()}")
        print(f"Fingerprint: {CSEMCodec(key).fingerprint}")
        sys.exit(0)

    env_hex = os.environ.get("CSEM_PSK_HEX")
    if env_hex:
        return CSEMCodec.key_from_hex(env_hex)

    if key_file.is_file():
        return CSEMCodec.key_from_hex(key_file.read_text(encoding="utf-8"))

    print(f"[ERROR] No encryption key found at {key_file} (or env CSEM_PSK_HEX).")
    print("Run first: python3 csem_app.py --gen-key")
    sys.exit(1)


def main() -> None:
    parser = argparse.ArgumentParser(description="CSEM Off-Grid Encrypted LoRa Chat (CM5)")
    parser.add_argument("--port", default=DEFAULT_PORT, help=f"UART device (default: {DEFAULT_PORT})")
    parser.add_argument("--baud", type=int, default=DEFAULT_BAUD, help="UART baud rate (default: 115200)")
    parser.add_argument("--key-file", type=Path, default=DEFAULT_KEY_FILE, help="Path to 64-hex-char PSK file")
    parser.add_argument("--gen-key", action="store_true", help="Generate a new 32-byte PSK and exit")
    parser.add_argument("--ack-timeout", type=float, default=ACK_TIMEOUT_S, help="ACK wait timeout (seconds)")
    parser.add_argument("--retries", type=int, default=MAX_RETRIES, help="Max Stop-and-Wait attempts per chunk")
    args = parser.parse_args()

    key = load_or_create_key(args.key_file, gen_only=args.gen_key)
    codec = CSEMCodec(key)

    print(f"[CSEM] Opening {args.port} @ {args.baud} (Key FP: {codec.fingerprint})...")
    try:
        client = CSEMClient(
            port=args.port,
            baud=args.baud,
            codec=codec,
            ack_timeout=args.ack_timeout,
            max_retries=args.retries,
        )
    except serial.SerialException as exc:
        print(f"[ERROR] Could not open {args.port}: {exc}")
        print("Check: (1) ESP32-S3 TX/RX/GND wiring, (2) sphone in dialout group, (3) udev rule name.")
        sys.exit(1)

    client.start()
    print("[CSEM] Ready! Type a message, or /img <path>, /ping, /status, /quit")

    try:
        while True:
            line = input("> ").strip()
            if not line:
                continue
            if line in ("/quit", "/exit"):
                break
            if line == "/status":
                client.print_status()
            elif line == "/ping":
                client.send_text("ping")
            elif line.startswith("/img "):
                img_path = line[5:].strip()
                client.send_image(img_path)
            else:
                client.send_text(line)
    except (KeyboardInterrupt, EOFError):
        print()
    finally:
        client.close()
        print("[CSEM] Closed cleanly.")


if __name__ == "__main__":
    main()
