// Wire-compatible Dart port of lora_core.py for CSEM Android Companion App.
//
// Outer UART frame (USB-OTG <-> ESP32-S3 N8R8 @ 115200):
//   [0xAA, 0x55, len, ...payload...]
//
// LoRa payload:
//   Byte 0:      PROTOCOL_VERSION (0x01)
//   Byte 1:      PKT_TYPE (0x01=TEXT, 0x02=IMG, 0x03=ACK, 0x04=NACK)
//   Bytes 2..13: 12-byte CSPRNG nonce (Random.secure())
//   Bytes 14..N: ChaCha20-Poly1305 ciphertext + 16-byte Poly1305 MAC tag
//                AAD = [version, pkt_type]

import 'dart:math';
import 'dart:typed_data';

import 'package:crypto/crypto.dart' as crypto;
import 'package:cryptography/cryptography.dart';

const int uartSync1 = 0xAA;
const int uartSync2 = 0x55;
const int protocolVersion = 0x01;

const int pktDataText = 0x01;
const int pktDataImg = 0x02;
const int pktAck = 0x03;
const int pktNack = 0x04;

const int nonceLen = 12;
const int tagLen = 16;
const int headerLen = 2;
const int chunkSize = 200;
const int maxLoraPayload = 250;

class DecodedPacket {
  final int pktType;
  final int msgId;
  final int chunkIdx;
  final int totalChunks;
  final Uint8List data;

  const DecodedPacket({
    required this.pktType,
    required this.msgId,
    required this.chunkIdx,
    this.totalChunks = 1,
    required this.data,
  });
}

class CsemCodec {
  final Uint8List keyBytes;
  final Chacha20 _cipher = Chacha20.poly1305Aead();
  late final SecretKey _secretKey;
  final Random _rng = Random.secure();

  CsemCodec(this.keyBytes) {
    if (keyBytes.length != 32) {
      throw ArgumentError(
          'ChaCha20-Poly1305 key must be 32 bytes, got ${keyBytes.length}');
    }
    _secretKey = SecretKey(keyBytes);
  }

  /// Non-secret SHA-256 prefix (matches Python CSEMCodec.fingerprint, e.g. F50E636C).
  String get fingerprint {
    final digest = crypto.sha256.convert(keyBytes);
    return digest.toString().substring(0, 8).toUpperCase();
  }

  static Uint8List generateKey() {
    final rng = Random.secure();
    return Uint8List.fromList(List<int>.generate(32, (_) => rng.nextInt(256)));
  }

  static Uint8List keyFromHex(String hex) {
    final clean = hex.replaceAll(RegExp(r'[\s:]'), '');
    if (clean.length != 64) {
      throw const FormatException('Expected 64 hex chars (32 bytes).');
    }
    final out = Uint8List(32);
    for (var i = 0; i < 32; i++) {
      out[i] = int.parse(clean.substring(i * 2, i * 2 + 2), radix: 16);
    }
    return out;
  }

  static String keyToHex(Uint8List bytes) =>
      bytes.map((b) => b.toRadixString(16).padLeft(2, '0')).join();

  Future<Uint8List> _seal(int pktType, Uint8List plaintext) async {
    final header = Uint8List.fromList([protocolVersion, pktType]);
    final nonce =
        Uint8List.fromList(List<int>.generate(nonceLen, (_) => _rng.nextInt(256)));
    final box = await _cipher.encrypt(
      plaintext,
      secretKey: _secretKey,
      nonce: nonce,
      aad: header,
    );
    final out = BytesBuilder(copy: false)
      ..add(header)
      ..add(nonce)
      ..add(box.cipherText)
      ..add(box.mac.bytes);
    final packet = out.toBytes();
    if (packet.length > maxLoraPayload) {
      throw StateError(
          'Packet size ${packet.length} exceeds maxLoraPayload ($maxLoraPayload)');
    }
    return packet;
  }

  Future<Uint8List> encodeDataChunk({
    required int pktType,
    required int msgId,
    required int chunkIdx,
    required int totalChunks,
    required Uint8List data,
  }) async {
    if (data.length > chunkSize) {
      throw ArgumentError('Chunk exceeds $chunkSize bytes: ${data.length}');
    }
    final pt = Uint8List(6 + data.length);
    final bd = ByteData.sublistView(pt);
    bd.setUint16(0, msgId & 0xFFFF, Endian.big);
    bd.setUint16(2, chunkIdx & 0xFFFF, Endian.big);
    bd.setUint16(4, totalChunks & 0xFFFF, Endian.big);
    pt.setRange(6, pt.length, data);
    return _seal(pktType, pt);
  }

  Future<Uint8List> encodeAck(int msgId, int chunkIdx,
      {bool nack = false}) async {
    final pt = Uint8List(4);
    final bd = ByteData.sublistView(pt);
    bd.setUint16(0, msgId & 0xFFFF, Endian.big);
    bd.setUint16(2, chunkIdx & 0xFFFF, Endian.big);
    return _seal(nack ? pktNack : pktAck, pt);
  }

  Future<DecodedPacket?> decodePacket(Uint8List raw) async {
    const minLen = headerLen + nonceLen + tagLen + 4;
    if (raw.length < minLen) return null;

    final ver = raw[0];
    final pktType = raw[1];
    if (ver != protocolVersion) return null;
    if (pktType != pktDataText &&
        pktType != pktDataImg &&
        pktType != pktAck &&
        pktType != pktNack) {
      return null;
    }

    final header = raw.sublist(0, headerLen);
    final nonce = raw.sublist(headerLen, headerLen + nonceLen);
    const ctStart = headerLen + nonceLen;
    final macStart = raw.length - tagLen;
    final cipherText = raw.sublist(ctStart, macStart);
    final macBytes = raw.sublist(macStart);

    try {
      final box = SecretBox(cipherText, nonce: nonce, mac: Mac(macBytes));
      final pt = Uint8List.fromList(
        await _cipher.decrypt(box, secretKey: _secretKey, aad: header),
      );
      final bd = ByteData.sublistView(pt);

      if (pktType == pktDataText || pktType == pktDataImg) {
        if (pt.length < 6) return null;
        final msgId = bd.getUint16(0, Endian.big);
        final chunkIdx = bd.getUint16(2, Endian.big);
        final total = bd.getUint16(4, Endian.big);
        if (total == 0 || chunkIdx >= total) return null;
        return DecodedPacket(
          pktType: pktType,
          msgId: msgId,
          chunkIdx: chunkIdx,
          totalChunks: total,
          data: pt.sublist(6),
        );
      }

      if (pt.length != 4) return null;
      return DecodedPacket(
        pktType: pktType,
        msgId: bd.getUint16(0, Endian.big),
        chunkIdx: bd.getUint16(2, Endian.big),
        data: Uint8List(0),
      );
    } on SecretBoxAuthenticationError {
      return null;
    } catch (_) {
      return null;
    }
  }
}

Uint8List wrapUartFrame(Uint8List payload) {
  if (payload.isEmpty || payload.length > 255) {
    throw ArgumentError('Payload must be 1..255 bytes, got ${payload.length}');
  }
  final frame = Uint8List(3 + payload.length);
  frame[0] = uartSync1;
  frame[1] = uartSync2;
  frame[2] = payload.length;
  frame.setRange(3, frame.length, payload);
  return frame;
}

List<Uint8List> chunkBytes(Uint8List data, [int size = chunkSize]) {
  if (data.isEmpty) return [Uint8List(0)];
  final chunks = <Uint8List>[];
  for (var i = 0; i < data.length; i += size) {
    final end = (i + size < data.length) ? i + size : data.length;
    chunks.add(data.sublist(i, end));
  }
  return chunks;
}
