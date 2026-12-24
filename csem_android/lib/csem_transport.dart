// USB-OTG Serial + Stop-and-Wait ARQ transport for CSEM Android Companion App.

import 'dart:async';
import 'dart:convert';
import 'dart:io';
import 'dart:math';
import 'dart:typed_data';

import 'package:flutter/foundation.dart';
import 'package:flutter_image_compress/flutter_image_compress.dart';
import 'package:path_provider/path_provider.dart';
import 'package:shared_preferences/shared_preferences.dart';
import 'package:usb_serial/usb_serial.dart';

import 'lora_core.dart';

const String _prefKeyHex = 'csem_psk_hex';
const int _uartBaud = 115200;
const Duration _frameTimeout = Duration(milliseconds: 1500);
const Duration _ackTimeout = Duration(milliseconds: 4000);
const int _maxRetries = 5;

enum MsgStatus { sending, sent, failed, received }

class ChatMessage {
  final int id;
  final int msgId;
  final bool isOut;
  final bool isImage;
  final String body;
  final String? imagePath;
  MsgStatus status;
  String progress;
  final DateTime timestamp;

  ChatMessage({
    required this.id,
    required this.msgId,
    required this.isOut,
    required this.isImage,
    required this.body,
    this.imagePath,
    required this.status,
    this.progress = '',
    DateTime? timestamp,
  }) : timestamp = timestamp ?? DateTime.now();
}

class _Reassembly {
  final int pktType;
  final int total;
  final Map<int, Uint8List> chunks = {};
  _Reassembly(this.pktType, this.total);
}

enum _ParseState { sync1, sync2, len, payload }

class CsemTransport extends ChangeNotifier {
  CsemCodec? codec;
  UsbPort? _port;
  StreamSubscription<Uint8List>? _sub;
  bool connected = false;
  String statusDetail = 'Disconnected';

  final List<ChatMessage> messages = [];
  int txPackets = 0;
  int rxPackets = 0;
  int acksReceived = 0;
  int retriesTotal = 0;
  int badTagCount = 0;

  int _localId = 1;
  int _nextMsgId = Random.secure().nextInt(0xFFFF);

  // UART frame parser state
  _ParseState _state = _ParseState.sync1;
  int _expectedLen = 0;
  final List<int> _buf = [];
  DateTime _lastByte = DateTime.now();

  final Map<String, Completer<int>> _ackWaiters = {};
  final Map<int, _Reassembly> _reassembly = {};
  final Map<int, Set<int>> _seenChunks = {};

  String get fingerprint => codec?.fingerprint ?? 'NO KEY';

  Future<void> init() async {
    final prefs = await SharedPreferences.getInstance();
    final saved = prefs.getString(_prefKeyHex);
    if (saved != null && saved.length == 64) {
      codec = CsemCodec(CsemCodec.keyFromHex(saved));
    }
    notifyListeners();
    await connectFirstUsb();
  }

  Future<void> saveKeyHex(String hex) async {
    final key = CsemCodec.keyFromHex(hex);
    codec = CsemCodec(key);
    final prefs = await SharedPreferences.getInstance();
    await prefs.setString(_prefKeyHex, CsemCodec.keyToHex(key));
    notifyListeners();
  }

  Future<bool> connectFirstUsb() async {
    await disconnect();
    final devices = await UsbSerial.listDevices();
    if (devices.isEmpty) {
      statusDetail = 'No ESP32-S3 USB-OTG device found';
      notifyListeners();
      return false;
    }

    final dev = devices.first;
    final port = await dev.create();
    if (port == null || !(await port.open())) {
      statusDetail = 'Failed to open USB serial port';
      notifyListeners();
      return false;
    }

    await port.setDTR(false);
    await port.setRTS(false);
    await port.setPortParameters(
      _uartBaud,
      UsbPort.DATABITS_8,
      UsbPort.STOPBITS_1,
      UsbPort.PARITY_NONE,
    );

    _port = port;
    _sub = port.inputStream?.listen(
      _onSerialBytes,
      onError: (e) {
        statusDetail = 'USB error: $e';
        connected = false;
        notifyListeners();
      },
      onDone: () {
        statusDetail = 'USB disconnected';
        connected = false;
        notifyListeners();
      },
    );

    connected = true;
    statusDetail = '${dev.productName ?? 'ESP32-S3'} @ $_uartBaud';
    notifyListeners();
    return true;
  }

  Future<void> disconnect() async {
    await _sub?.cancel();
    _sub = null;
    await _port?.close();
    _port = null;
    connected = false;
    statusDetail = 'Disconnected';
    notifyListeners();
  }

  void _onSerialBytes(Uint8List data) {
    final now = DateTime.now();
    if (_state != _ParseState.sync1 &&
        now.difference(_lastByte) > _frameTimeout) {
      _resetParser();
    }
    _lastByte = now;

    for (final b in data) {
      switch (_state) {
        case _ParseState.sync1:
          if (b == uartSync1) _state = _ParseState.sync2;
          break;
        case _ParseState.sync2:
          if (b == uartSync2) {
            _state = _ParseState.len;
          } else if (b != uartSync1) {
            _state = _ParseState.sync1;
          }
          break;
        case _ParseState.len:
          if (b == 0) {
            _resetParser();
          } else {
            _expectedLen = b;
            _buf.clear();
            _state = _ParseState.payload;
          }
          break;
        case _ParseState.payload:
          _buf.add(b);
          if (_buf.length >= _expectedLen) {
            final payload = Uint8List.fromList(_buf);
            _resetParser();
            _handleRawPacket(payload);
          }
          break;
      }
    }
  }

  void _resetParser() {
    _state = _ParseState.sync1;
    _expectedLen = 0;
    _buf.clear();
  }

  Future<void> _handleRawPacket(Uint8List raw) async {
    final c = codec;
    if (c == null) return;
    final pkt = await c.decodePacket(raw);
    if (pkt == null) {
      badTagCount++;
      notifyListeners();
      return;
    }

    rxPackets++;
    if (pkt.pktType == pktAck || pkt.pktType == pktNack) {
      if (pkt.pktType == pktAck) acksReceived++;
      final k = '${pkt.msgId}:${pkt.chunkIdx}';
      final waiter = _ackWaiters.remove(k);
      if (waiter != null && !waiter.isCompleted) {
        waiter.complete(pkt.pktType);
      }
      notifyListeners();
      return;
    }

    // Always ACK valid data chunks (handles lost-ACK retries)
    final ack = await c.encodeAck(pkt.msgId, pkt.chunkIdx);
    await _writeFrame(ack);

    final seen = _seenChunks.putIfAbsent(pkt.msgId, () => <int>{});
    if (seen.contains(pkt.chunkIdx)) return;
    seen.add(pkt.chunkIdx);

    final r = _reassembly.putIfAbsent(
      pkt.msgId,
      () => _Reassembly(pkt.pktType, pkt.totalChunks),
    );
    r.chunks[pkt.chunkIdx] = pkt.data;
    if (r.chunks.length < r.total) return;

    final out = BytesBuilder(copy: false);
    for (var i = 0; i < r.total; i++) {
      out.add(r.chunks[i]!);
    }
    final full = out.toBytes();
    _reassembly.remove(pkt.msgId);

    if (r.pktType == pktDataText) {
      messages.add(ChatMessage(
        id: _localId++,
        msgId: pkt.msgId,
        isOut: false,
        isImage: false,
        body: utf8.decode(full, allowMalformed: true),
        status: MsgStatus.received,
      ));
    } else {
      final dir = await getApplicationDocumentsDirectory();
      final f = File('${dir.path}/csem_rx_${DateTime.now().millisecondsSinceEpoch}.webp');
      await f.writeAsBytes(full);
      messages.add(ChatMessage(
        id: _localId++,
        msgId: pkt.msgId,
        isOut: false,
        isImage: true,
        body: 'WebP image · ${(full.length / 1024).toStringAsFixed(1)} KB',
        imagePath: f.path,
        status: MsgStatus.received,
      ));
    }
    notifyListeners();
  }

  Future<bool> _writeFrame(Uint8List payload) async {
    final p = _port;
    if (p == null || !connected) return false;
    await p.write(wrapUartFrame(payload));
    txPackets++;
    notifyListeners();
    return true;
  }

  Future<bool> _sendChunk(
    ChatMessage msg,
    int pktType,
    int idx,
    int total,
    Uint8List data,
  ) async {
    final c = codec;
    if (c == null) return false;
    final key = '${msg.msgId}:$idx';

    for (var attempt = 1; attempt <= _maxRetries; attempt++) {
      final waiter = Completer<int>();
      _ackWaiters[key] = waiter;
      msg.progress = total > 1 ? '${idx + 1}/$total' : '';
      if (attempt > 1) msg.progress = '${msg.progress} · retry ${attempt - 1}'.trim();
      notifyListeners();

      final payload = await c.encodeDataChunk(
        pktType: pktType,
        msgId: msg.msgId,
        chunkIdx: idx,
        totalChunks: total,
        data: data,
      );
      if (!await _writeFrame(payload)) {
        _ackWaiters.remove(key);
        return false;
      }

      int? res;
      try {
        res = await waiter.future.timeout(_ackTimeout);
      } on TimeoutException {
        _ackWaiters.remove(key);
      }

      if (res == pktAck) return true;
      if (attempt < _maxRetries) {
        retriesTotal++;
        notifyListeners();
      }
    }
    return false;
  }

  Future<void> sendText(String raw) async {
    final text = raw.trim();
    if (text.isEmpty) return;
    final msgId = _nextMsgId = (_nextMsgId + 1) & 0xFFFF;
    final msg = ChatMessage(
      id: _localId++,
      msgId: msgId,
      isOut: true,
      isImage: false,
      body: text,
      status: MsgStatus.sending,
    );
    messages.add(msg);
    notifyListeners();

    if (!connected || codec == null) {
      msg.status = MsgStatus.failed;
      msg.progress = codec == null ? 'No key' : 'No radio';
      notifyListeners();
      return;
    }

    final chunks = chunkBytes(Uint8List.fromList(utf8.encode(text)));
    for (var i = 0; i < chunks.length; i++) {
      if (!await _sendChunk(msg, pktDataText, i, chunks.length, chunks[i])) {
        msg.status = MsgStatus.failed;
        msg.progress = 'No ACK';
        notifyListeners();
        return;
      }
    }
    msg.status = MsgStatus.sent;
    msg.progress = '';
    notifyListeners();
  }

  Future<void> sendImage(String path) async {
    Uint8List? webp;
    int qUsed = 50;
    for (final q in [55, 40, 28, 18]) {
      final out = await FlutterImageCompress.compressWithFile(
        path,
        minWidth: 160,
        minHeight: 160,
        quality: q,
        format: CompressFormat.webp,
      );
      if (out != null && (webp == null || out.length < webp.length)) {
        webp = Uint8List.fromList(out);
        qUsed = q;
      }
      if (webp != null && webp.length <= 6000) break;
    }
    if (webp == null) return;

    final dir = await getApplicationDocumentsDirectory();
    final local = File('${dir.path}/csem_tx_${DateTime.now().millisecondsSinceEpoch}.webp');
    await local.writeAsBytes(webp);

    final chunks = chunkBytes(webp);
    final msgId = _nextMsgId = (_nextMsgId + 1) & 0xFFFF;
    final msg = ChatMessage(
      id: _localId++,
      msgId: msgId,
      isOut: true,
      isImage: true,
      body: 'WebP · Q$qUsed · ${(webp.length / 1024).toStringAsFixed(1)} KB',
      imagePath: local.path,
      status: MsgStatus.sending,
      progress: '0/${chunks.length}',
    );
    messages.add(msg);
    notifyListeners();

    if (!connected || codec == null) {
      msg.status = MsgStatus.failed;
      msg.progress = codec == null ? 'No key' : 'No radio';
      notifyListeners();
      return;
    }

    for (var i = 0; i < chunks.length; i++) {
      if (!await _sendChunk(msg, pktDataImg, i, chunks.length, chunks[i])) {
        msg.status = MsgStatus.failed;
        msg.progress = 'chunk ${i + 1}/${chunks.length}';
        notifyListeners();
        return;
      }
    }
    msg.status = MsgStatus.sent;
    msg.progress = '';
    notifyListeners();
  }

  Future<void> retryMessage(ChatMessage msg) async {
    if (!msg.isOut) return;
    if (!connected || codec == null) {
      msg.status = MsgStatus.failed;
      msg.progress = codec == null ? 'No key' : 'No radio';
      notifyListeners();
      return;
    }

    msg.status = MsgStatus.sending;
    msg.progress = 'retrying';
    notifyListeners();

    Uint8List data;
    int pktType;
    if (!msg.isImage) {
      data = Uint8List.fromList(utf8.encode(msg.body));
      pktType = pktDataText;
    } else if (msg.imagePath != null && await File(msg.imagePath!).exists()) {
      data = await File(msg.imagePath!).readAsBytes();
      pktType = pktDataImg;
    } else {
      msg.status = MsgStatus.failed;
      msg.progress = 'Missing file';
      notifyListeners();
      return;
    }

    final chunks = chunkBytes(data);
    for (var i = 0; i < chunks.length; i++) {
      if (!await _sendChunk(msg, pktType, i, chunks.length, chunks[i])) {
        msg.status = MsgStatus.failed;
        msg.progress = 'No ACK';
        notifyListeners();
        return;
      }
    }
    msg.status = MsgStatus.sent;
    msg.progress = '';
    notifyListeners();
  }

  void clearHistory() {
    messages.clear();
    notifyListeners();
  }

  @override
  void dispose() {
    disconnect();
    super.dispose();
  }
}
