"""
CSEM Core Crypto, Framing, Chunking & WebP Image Compression Module.

Wire Format (inside UART1 frame [0xAA, 0x55, len, ...payload...]):
  Byte 0:      PROTOCOL_VERSION (0x01)
  Byte 1:      PACKET_TYPE
                 0x01 = DATA_TEXT
                 0x02 = DATA_IMG_CHUNK
                 0x03 = ACK
                 0x04 = NACK
  Bytes 2..13: 12-byte CSPRNG nonce (os.urandom(12))
  Bytes 14..N: ChaCha20-Poly1305 ciphertext + 16-byte authentication tag
               AAD = bytes([version, pkt_type])

Decrypted Plaintext Layouts:
  DATA_TEXT / DATA_IMG_CHUNK:
    msg_id (2B uint16 BE) | chunk_idx (2B uint16 BE) | total_chunks (2B uint16 BE) | data (<=200B)
  ACK / NACK:
    msg_id (2B uint16 BE) | chunk_idx (2B uint16 BE)

Max LoRa Payload Size:
  30 bytes overhead (2 header + 12 nonce + 16 Poly1305 tag)
  + 6 bytes chunk header
  + 200 bytes chunk data
  = 236 bytes (safely under SX1278 255-byte FIFO limit)
"""

from __future__ import annotations

import hashlib
import io
import os
import struct
from dataclasses import dataclass
from typing import List, Optional, Tuple

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import ChaCha20Poly1305

# ── Protocol Constants ────────────────────────────────────────────────────────
UART_SYNC_1 = 0xAA
UART_SYNC_2 = 0x55

PROTOCOL_VERSION = 0x01

PKT_DATA_TEXT = 0x01
PKT_DATA_IMG = 0x02
PKT_ACK = 0x03
PKT_NACK = 0x04

NONCE_LEN = 12
TAG_LEN = 16
HEADER_LEN = 2  # version + pkt_type
CHUNK_SIZE = 200
MAX_LORA_PAYLOAD = 250  # Hardware FIFO is 255 bytes

_DATA_HDR_FMT = "!HHH"  # msg_id, chunk_idx, total_chunks
_DATA_HDR_SIZE = struct.calcsize(_DATA_HDR_FMT)
_ACK_HDR_FMT = "!HH"  # msg_id, chunk_idx
_ACK_HDR_SIZE = struct.calcsize(_ACK_HDR_FMT)


@dataclass(frozen=True)
class DecodedPacket:
    pkt_type: int
    msg_id: int
    chunk_idx: int
    total_chunks: int = 1
    data: bytes = b""


class CSEMCodec:
    """Encrypts/decrypts CSEM LoRa packets with ChaCha20-Poly1305."""

    def __init__(self, key: bytes) -> None:
        if len(key) != 32:
            raise ValueError(f"ChaCha20-Poly1305 key must be exactly 32 bytes, got {len(key)}")
        self._key = key
        self._aead = ChaCha20Poly1305(key)

    @property
    def fingerprint(self) -> str:
        """Short non-secret SHA-256 prefix for verifying both devices share the same key."""
        return hashlib.sha256(self._key).hexdigest()[:8].upper()

    @staticmethod
    def generate_key() -> bytes:
        return os.urandom(32)

    @staticmethod
    def key_from_hex(hex_str: str) -> bytes:
        cleaned = hex_str.strip().replace(" ", "").replace(":", "")
        key = bytes.fromhex(cleaned)
        if len(key) != 32:
            raise ValueError(f"Expected 64 hex chars (32 bytes), got {len(key)} bytes")
        return key

    def _seal(self, pkt_type: int, plaintext: bytes) -> bytes:
        header = bytes([PROTOCOL_VERSION, pkt_type])
        nonce = os.urandom(NONCE_LEN)
        ct = self._aead.encrypt(nonce, plaintext, header)
        packet = header + nonce + ct
        if len(packet) > MAX_LORA_PAYLOAD:
            raise ValueError(
                f"Packet size {len(packet)} exceeds MAX_LORA_PAYLOAD ({MAX_LORA_PAYLOAD})"
            )
        return packet

    def encode_data_chunk(
        self, pkt_type: int, msg_id: int, chunk_idx: int, total_chunks: int, data: bytes
    ) -> bytes:
        if pkt_type not in (PKT_DATA_TEXT, PKT_DATA_IMG):
            raise ValueError(f"Invalid data packet type: {pkt_type}")
        if len(data) > CHUNK_SIZE:
            raise ValueError(f"Chunk data {len(data)} bytes exceeds CHUNK_SIZE ({CHUNK_SIZE})")
        plaintext = struct.pack(_DATA_HDR_FMT, msg_id & 0xFFFF, chunk_idx, total_chunks) + data
        return self._seal(pkt_type, plaintext)

    def encode_ack(self, msg_id: int, chunk_idx: int, nack: bool = False) -> bytes:
        pkt_type = PKT_NACK if nack else PKT_ACK
        plaintext = struct.pack(_ACK_HDR_FMT, msg_id & 0xFFFF, chunk_idx)
        return self._seal(pkt_type, plaintext)

    def decode_packet(self, raw_payload: bytes) -> Optional[DecodedPacket]:
        """Decrypt and verify a LoRa payload. Returns None if malformed or invalid tag."""
        min_len = HEADER_LEN + NONCE_LEN + TAG_LEN + _ACK_HDR_SIZE
        if len(raw_payload) < min_len:
            return None

        version = raw_payload[0]
        pkt_type = raw_payload[1]
        if version != PROTOCOL_VERSION:
            return None
        if pkt_type not in (PKT_DATA_TEXT, PKT_DATA_IMG, PKT_ACK, PKT_NACK):
            return None

        header = raw_payload[:HEADER_LEN]
        nonce = raw_payload[HEADER_LEN : HEADER_LEN + NONCE_LEN]
        ct = raw_payload[HEADER_LEN + NONCE_LEN :]

        try:
            plaintext = self._aead.decrypt(nonce, ct, header)
        except InvalidTag:
            return None

        if pkt_type in (PKT_DATA_TEXT, PKT_DATA_IMG):
            if len(plaintext) < _DATA_HDR_SIZE:
                return None
            msg_id, chunk_idx, total_chunks = struct.unpack(
                _DATA_HDR_FMT, plaintext[:_DATA_HDR_SIZE]
            )
            if total_chunks == 0 or chunk_idx >= total_chunks:
                return None
            return DecodedPacket(
                pkt_type=pkt_type,
                msg_id=msg_id,
                chunk_idx=chunk_idx,
                total_chunks=total_chunks,
                data=plaintext[_DATA_HDR_SIZE:],
            )

        # ACK / NACK
        if len(plaintext) != _ACK_HDR_SIZE:
            return None
        msg_id, chunk_idx = struct.unpack(_ACK_HDR_FMT, plaintext)
        return DecodedPacket(pkt_type=pkt_type, msg_id=msg_id, chunk_idx=chunk_idx)


def wrap_uart_frame(payload: bytes) -> bytes:
    """Wrap raw LoRa payload in UART1 frame: [0xAA, 0x55, len, ...payload...]."""
    if not (1 <= len(payload) <= 255):
        raise ValueError(f"UART frame payload must be 1..255 bytes, got {len(payload)}")
    return bytes([UART_SYNC_1, UART_SYNC_2, len(payload)]) + payload


def chunk_bytes(data: bytes, chunk_size: int = CHUNK_SIZE) -> List[bytes]:
    """Split arbitrary bytes into chunks of at most chunk_size bytes."""
    if not data:
        return [b""]
    return [data[i : i + chunk_size] for i in range(0, len(data), chunk_size)]


def compress_image_to_webp(
    image_path: str,
    max_dim: int = 160,
    max_bytes: int = 6000,
    min_quality: int = 15,
) -> Tuple[bytes, Tuple[int, int], int]:
    """
    Compress an image to compact WebP suitable for 433 MHz LoRa SF7 transfer.

    Returns (webp_bytes, (width, height), quality_used).
    """
    from PIL import Image  # Lazy import so text-only chat works even without Pillow

    with Image.open(image_path) as img:
        img = img.convert("RGB")
        img.thumbnail((max_dim, max_dim))

        # Iteratively lower quality (then dimensions if needed) until <= max_bytes
        for scale_attempt in range(3):
            for quality in (60, 45, 35, 25, min_quality):
                buf = io.BytesIO()
                img.save(buf, format="WEBP", quality=quality, method=6)
                data = buf.getvalue()
                if len(data) <= max_bytes:
                    return data, img.size, quality
            # Still too large: shrink by 25% and try again
            new_w = max(48, int(img.width * 0.75))
            new_h = max(48, int(img.height * 0.75))
            img = img.resize((new_w, new_h))

        # Fallback: return smallest achieved WebP
        buf = io.BytesIO()
        img.save(buf, format="WEBP", quality=min_quality, method=6)
        return buf.getvalue(), img.size, min_quality
