// Tri-mode transport for CSEM Android Companion App:
//   1. Wi-Fi Bridge (default): TCP socket to ESP32-S3 SoftAP (192.168.4.1:4330)
//   2. BLE NUS: Nordic UART Service to ESP32-S3 ("CSEM-LoRa-BLE") — low-power pocket link!
//   3. USB-OTG Serial: wired fallback to ESP32-S3 @ 115200 8N1
//
// All 3 modes carry the exact same binary frame: [0xAA, 0x55, len, ...payload...]
// encrypted end-to-end with ChaCha20-Poly1305 AEAD.

import 'dart:async';
import 'dart:convert';
import 'dart:io';
import 'dart:math';
import 'dart:typed_data';

import 'package:flutter/foundation.dart';
import 'package:flutter_blue_plus/flutter_blue_plus.dart';
import 'package:flutter_image_compress/flutter_image_compress.dart';
import 'package:path_provider/path_provider.dart';
import 'package:permission_handler/permission_handler.dart';
import 'package:shared_preferences/shared_preferences.dart';
import 'package:usb_serial/usb_serial.dart';

import 'lora_core.dart';

const String _prefKeyHex = 'csem_psk_hex';
const String _prefMode = 'csem_transport_mode'; // "wifi" | "ble" | "usb"
const String _prefHost = 'csem_bridge_host';
const String _prefPort = 'csem_bridge_port';

const String defaultBridgeHost = '192.168.4.1';
const int defaultBridgePort = 4330;
const int _uartBaud = 115200;

// Nordic UART Service (NUS) UUIDs matching csem_bridge.ino
const String bleDeviceName = 'CSEM-LoRa-BLE';
final Guid nusServiceUuid = Guid('6E400001-B5A3-F393-E0A9-E50E24DCCA9E');
final Guid nusRxCharUuid = Guid('6E400002-B5A3-F393-E0A9-E50E24DCCA9E'); // Phone -> ESP32
final Guid nusTxCharUuid = Guid('6E400003-B5A3-F393-E0A9-E50E24DCCA9E'); // ESP32 -> Phone

const Duration _frameTimeout = Duration(milliseconds: 1500);
const Duration _ackTimeout = Duration(milliseconds: 4500);
const int _maxRetries = 5;

enum LinkMode { wifi, ble, usb }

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
  LinkMode mode = LinkMode.wifi;
  String bridgeHost = defaultBridgeHost;
  int bridgePort = defaultBridgePort;

  UsbPort? _usbPort;
  Socket? _tcpSocket;
  BluetoothDevice? _bleDevice;
  BluetoothCharacteristic? _bleRxChar;
  StreamSubscription<Uint8List>? _sub;
  StreamSubscription<List<int>>? _bleNotifySub;
  StreamSubscription<BluetoothConnectionState>? _bleConnSub;
  int _bleChunkSize = 20;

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
    final savedKey = prefs.getString(_prefKeyHex);
    if (savedKey != null && savedKey.length == 64) {
      codec = CsemCodec(CsemCodec.keyFromHex(savedKey));
    }
    final savedMode = prefs.getString(_prefMode);
    if (savedMode == 'ble') {
      mode = LinkMode.ble;
    } else if (savedMode == 'usb') {
      mode = LinkMode.usb;
    }
    bridgeHost = prefs.getString(_prefHost) ?? defaultBridgeHost;
    bridgePort =
        int.tryParse(prefs.getString(_prefPort) ?? '') ?? defaultBridgePort;
    notifyListeners();
    await connect();
  }

  Future<void> saveKeyHex(String hex) async {
    final key = CsemCodec.keyFromHex(hex);
    codec = CsemCodec(key);
    final prefs = await SharedPreferences.getInstance();
    await prefs.setString(_prefKeyHex, CsemCodec.keyToHex(key));
    notifyListeners();
  }

  Future<void> saveConnectionSettings({
    required LinkMode newMode,
    required String host,
    required int port,
  }) async {
    mode = newMode;
    bridgeHost = host.trim().isEmpty ? defaultBridgeHost : host.trim();
    bridgePort = (port > 0 && port < 65536) ? port : defaultBridgePort;
    final prefs = await SharedPreferences.getInstance();
    final modeStr = switch (mode) {
      LinkMode.wifi => 'wifi',
      LinkMode.ble => 'ble',
      LinkMode.usb => 'usb',
    };
    await prefs.setString(_prefMode, modeStr);
    await prefs.setString(_prefHost, bridgeHost);
    await prefs.setString(_prefPort, bridgePort.toString());
    notifyListeners();
    await connect();
  }

  Future<bool> connect() async {
    return switch (mode) {
      LinkMode.wifi => connectWifiBridge(),
      LinkMode.ble => connectBleBridge(),
      LinkMode.usb => connectFirstUsb(),
    };
  }

  Future<bool> connectWifiBridge() async {
    await disconnect();
    statusDetail = 'Connecting to $bridgeHost:$bridgePort…';
    notifyListeners();
    try {
      final sock = await Socket.connect(
        bridgeHost,
        bridgePort,
        timeout: const Duration(seconds: 4),
      );
      sock.setOption(SocketOption.tcpNoDelay, true);
      _tcpSocket = sock;
      _resetParser();
      _sub = sock.listen(
        _onIncomingBytes,
        onError: (e) {
          statusDetail = 'Wi-Fi error: $e';
          connected = false;
          notifyListeners();
        },
        onDone: () {
          statusDetail = 'Wi-Fi bridge disconnected';
          connected = false;
          notifyListeners();
        },
      );
      connected = true;
      statusDetail = 'Wi-Fi $bridgeHost:$bridgePort';
      notifyListeners();
      return true;
    } catch (_) {
      statusDetail = 'Join Wi-Fi "CSEM-LoRa-Bridge" ($bridgeHost:$bridgePort)';
      connected = false;
      notifyListeners();
      return false;
    }
  }

  Future<bool> connectBleBridge() async {
    await disconnect();
    statusDetail = 'Requesting Bluetooth permissions…';
    notifyListeners();

    if (Platform.isAndroid) {
      final perms = await [
        Permission.bluetoothScan,
        Permission.bluetoothConnect,
        Permission.locationWhenInUse,
      ].request();
      final scanOk = (perms[Permission.bluetoothScan]?.isGranted ?? false) ||
          (perms[Permission.locationWhenInUse]?.isGranted ?? false);
      final connOk = perms[Permission.bluetoothConnect]?.isGranted ?? true;
      if (!scanOk && !connOk) {
        statusDetail = 'Bluetooth permission denied';
        notifyListeners();
        return false;
      }
    }

    try {
      final state = await FlutterBluePlus.adapterState.first;
      if (state != BluetoothAdapterState.on) {
        statusDetail = 'Turn on Bluetooth first';
        notifyListeners();
        return false;
      }

      statusDetail = 'Scanning for $bleDeviceName…';
      notifyListeners();

      BluetoothDevice? found;
      final scanSub = FlutterBluePlus.scanResults.listen((results) {
        for (final r in results) {
          final name = r.device.platformName;
          final advName = r.advertisementData.advName;
          final hasNus =
              r.advertisementData.serviceUuids.contains(nusServiceUuid);
          if (name == bleDeviceName || advName == bleDeviceName || hasNus) {
            found = r.device;
            break;
          }
        }
      });

      await FlutterBluePlus.startScan(
        timeout: const Duration(seconds: 8),
        withServices: [nusServiceUuid],
      );
      final deadline = DateTime.now().add(const Duration(seconds: 8));
      while (found == null && DateTime.now().isBefore(deadline)) {
        await Future.delayed(const Duration(milliseconds: 250));
      }
      await FlutterBluePlus.stopScan();
      await scanSub.cancel();

      if (found == null) {
        statusDetail = '$bleDeviceName not found nearby';
        notifyListeners();
        return false;
      }

      final dev = found!;
      statusDetail = 'Connecting to $bleDeviceName…';
      notifyListeners();
      await dev.connect(timeout: const Duration(seconds: 10));
      _bleDevice = dev;

      _bleConnSub = dev.connectionState.listen((s) {
        if (s == BluetoothConnectionState.disconnected) {
          connected = false;
          statusDetail = 'BLE disconnected';
          notifyListeners();
        }
      });

      if (Platform.isAndroid) {
        try {
          final mtu = await dev.requestMtu(247);
          _bleChunkSize = max(20, min(244, mtu - 3));
        } catch (_) {
          _bleChunkSize = 20;
        }
      }

      final services = await dev.discoverServices();
      BluetoothCharacteristic? rx;
      BluetoothCharacteristic? tx;
      for (final svc in services) {
        if (svc.uuid == nusServiceUuid) {
          for (final c in svc.characteristics) {
            if (c.uuid == nusRxCharUuid) rx = c;
            if (c.uuid == nusTxCharUuid) tx = c;
          }
        }
      }

      if (rx == null || tx == null) {
        await dev.disconnect();
        statusDetail = 'NUS service missing on device';
        notifyListeners();
        return false;
      }

      _bleRxChar = rx;
      _resetParser();
      await tx.setNotifyValue(true);
      _bleNotifySub = tx.onValueReceived.listen((bytes) {
        if (bytes.isNotEmpty) {
          _onIncomingBytes(Uint8List.fromList(bytes));
        }
      });

      connected = true;
      statusDetail = 'BLE $bleDeviceName (MTU ${_bleChunkSize + 3})';
      notifyListeners();
      return true;
    } catch (e) {
      statusDetail = 'BLE error: $e';
      connected = false;
      notifyListeners();
      return false;
    }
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

    _usbPort = port;
    _resetParser();
    _sub = port.inputStream?.listen(
      _onIncomingBytes,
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
    statusDetail = 'USB ${dev.productName ?? 'ESP32-S3'} @ $_uartBaud';
    notifyListeners();
    return true;
  }

  Future<void> disconnect() async {
    await _sub?.cancel();
    _sub = null;
    await _bleNotifySub?.cancel();
    _bleNotifySub = null;
    await _bleConnSub?.cancel();
    _bleConnSub = null;
    _bleRxChar = null;
    try {
      await _bleDevice?.disconnect();
    } catch (_) {}
    _bleDevice = null;
    try {
      await _tcpSocket?.close();
    } catch (_) {}
    _tcpSocket = null;
    try {
      await _usbPort?.close();
    } catch (_) {}
    _usbPort = null;
    connected = false;
    notifyListeners();
  }

  void _onIncomingBytes(Uint8List data) {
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
      final f = File(
          '${dir.path}/csem_rx_${DateTime.now().millisecondsSinceEpoch}.webp');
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
    if (!connected) return false;
    final frame = wrapUartFrame(payload);
    try {
      switch (mode) {
        case LinkMode.wifi:
          final sock = _tcpSocket;
          if (sock == null) return false;
          sock.add(frame);
          await sock.flush();
        case LinkMode.ble:
          final rx = _bleRxChar;
          if (rx == null) return false;
          final useNoResp = rx.properties.writeWithoutResponse;
          for (var off = 0; off < frame.length; off += _bleChunkSize) {
            final end = min(off + _bleChunkSize, frame.length);
            await rx.write(
              frame.sublist(off, end),
              withoutResponse: useNoResp,
            );
            if (end < frame.length) {
              await Future.delayed(const Duration(milliseconds: 12));
            }
          }
        case LinkMode.usb:
          final p = _usbPort;
          if (p == null) return false;
          await p.write(frame);
      }
      txPackets++;
      notifyListeners();
      return true;
    } catch (e) {
      statusDetail = 'Send error: $e';
      connected = false;
      notifyListeners();
      return false;
    }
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
      if (attempt > 1) {
        msg.progress = '${msg.progress} · retry ${attempt - 1}'.trim();
      }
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
      msg.progress = codec == null ? 'No key' : 'Offline';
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
    final local =
        File('${dir.path}/csem_tx_${DateTime.now().millisecondsSinceEpoch}.webp');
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
      msg.progress = codec == null ? 'No key' : 'Offline';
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
      msg.progress = codec == null ? 'No key' : 'Offline';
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
