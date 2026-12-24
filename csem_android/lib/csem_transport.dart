// Multi-contact tri-mode transport for csem. Android Companion App:
//   1. Wi-Fi Bridge (default): TCP socket to ESP32-S3 SoftAP (192.168.4.1:4330)
//   2. BLE NUS: Nordic UART Service to ESP32-S3 ("CSEM-LoRa-BLE")
//   3. USB-OTG Serial: wired fallback to ESP32-S3 @ 115200 8N1
//
// Features:
//   - Contact list with per-contact 32-byte ChaCha20-Poly1305 keys (auto-migrates v0.3 key)
//   - Multi-key incoming decryption (routes packets cleanly to the right contact)
//   - Stop-and-Wait ARQ, adaptive WebP compression & duplicate deduplication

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
const String _prefContacts = 'csem_contacts_v1';
const String _prefActiveContact = 'csem_active_contact_id';
const String _prefMode = 'csem_transport_mode';
const String _prefHost = 'csem_bridge_host';
const String _prefPort = 'csem_bridge_port';

const String defaultBridgeHost = '192.168.4.1';
const int defaultBridgePort = 4330;
const int _uartBaud = 115200;

const String bleDeviceName = 'CSEM-LoRa-BLE';
final Guid nusServiceUuid = Guid('6E400001-B5A3-F393-E0A9-E50E24DCCA9E');
final Guid nusRxCharUuid = Guid('6E400002-B5A3-F393-E0A9-E50E24DCCA9E');
final Guid nusTxCharUuid = Guid('6E400003-B5A3-F393-E0A9-E50E24DCCA9E');

const Duration _frameTimeout = Duration(milliseconds: 1500);
const Duration _ackTimeout = Duration(milliseconds: 4500);
const int _maxRetries = 5;

enum LinkMode { wifi, ble, usb }

enum MsgStatus { sending, sent, failed, received }

class Contact {
  final int id;
  final String name;
  final String pskHex;
  final String fingerprint;
  final String note;

  const Contact({
    required this.id,
    required this.name,
    required this.pskHex,
    required this.fingerprint,
    this.note = '',
  });

  Map<String, dynamic> toJson() => {
        'id': id,
        'name': name,
        'pskHex': pskHex,
        'fingerprint': fingerprint,
        'note': note,
      };

  factory Contact.fromJson(Map<String, dynamic> m) => Contact(
        id: m['id'] as int,
        name: m['name'] as String,
        pskHex: m['pskHex'] as String,
        fingerprint: m['fingerprint'] as String,
        note: (m['note'] as String?) ?? '',
      );
}

class ChatMessage {
  final int id;
  final int contactId;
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
    required this.contactId,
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
  final int contactId;
  final int pktType;
  final int total;
  final Map<int, Uint8List> chunks = {};
  _Reassembly(this.contactId, this.pktType, this.total);
}

enum _ParseState { sync1, sync2, len, payload }

class CsemTransport extends ChangeNotifier {
  final List<Contact> contacts = [];
  final Map<int, CsemCodec> _codecs = {};
  Contact? activeContact;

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

  final List<ChatMessage> allMessages = [];
  int txPackets = 0;
  int rxPackets = 0;
  int acksReceived = 0;
  int retriesTotal = 0;
  int badTagCount = 0;

  int _localId = 1;
  int _nextContactId = 1;
  int _nextMsgId = Random.secure().nextInt(0xFFFF);

  _ParseState _state = _ParseState.sync1;
  int _expectedLen = 0;
  final List<int> _buf = [];
  DateTime _lastByte = DateTime.now();

  final Map<String, Completer<int>> _ackWaiters = {};
  final Map<String, _Reassembly> _reassembly = {};
  final Map<String, Set<int>> _seenChunks = {};

  CsemCodec? get codec =>
      activeContact == null ? null : _codecs[activeContact!.id];

  String get fingerprint => activeContact?.fingerprint ?? 'no key';

  List<ChatMessage> get messages {
    final cid = activeContact?.id;
    if (cid == null) return const [];
    return allMessages.where((m) => m.contactId == cid).toList();
  }

  String lastPreviewFor(int contactId) {
    for (var i = allMessages.length - 1; i >= 0; i--) {
      final m = allMessages[i];
      if (m.contactId == contactId) {
        return m.isImage ? '[image] ${m.body}' : m.body;
      }
    }
    return 'no messages yet';
  }

  Future<void> init() async {
    final prefs = await SharedPreferences.getInstance();
    final rawContacts = prefs.getString(_prefContacts);
    if (rawContacts != null && rawContacts.isNotEmpty) {
      try {
        final decoded = jsonDecode(rawContacts) as List<dynamic>;
        for (final item in decoded) {
          final c = Contact.fromJson(item as Map<String, dynamic>);
          contacts.add(c);
          _codecs[c.id] = CsemCodec(CsemCodec.keyFromHex(c.pskHex));
          if (c.id >= _nextContactId) _nextContactId = c.id + 1;
        }
      } catch (_) {}
    }

    // Auto-migrate legacy single key from v0.1–v0.3
    if (contacts.isEmpty) {
      final legacyHex = prefs.getString(_prefKeyHex);
      if (legacyHex != null && legacyHex.length == 64) {
        final k = CsemCodec.keyFromHex(legacyHex);
        final c = Contact(
          id: _nextContactId++,
          name: 'cm5',
          pskHex: CsemCodec.keyToHex(k),
          fingerprint: CSEMCodecFp(k),
          note: 'primary device',
        );
        contacts.add(c);
        _codecs[c.id] = CsemCodec(k);
        await _persistContacts();
      }
    }

    final savedActive = prefs.getInt(_prefActiveContact);
    if (contacts.isNotEmpty) {
      activeContact = contacts.firstWhere(
        (c) => c.id == savedActive,
        orElse: () => contacts.first,
      );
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

  String CSEMCodecFp(Uint8List k) => CsemCodec(k).fingerprint;

  Future<void> _persistContacts() async {
    final prefs = await SharedPreferences.getInstance();
    await prefs.setString(
      _prefContacts,
      jsonEncode(contacts.map((c) => c.toJson()).toList()),
    );
    if (activeContact != null) {
      await prefs.setInt(_prefActiveContact, activeContact!.id);
    }
  }

  Future<Contact> addContact({
    required String name,
    required String pskHex,
    String note = '',
  }) async {
    final key = CsemCodec.keyFromHex(pskHex);
    final fp = CsemCodec(key).fingerprint;
    final c = Contact(
      id: _nextContactId++,
      name: name.trim().isEmpty ? 'peer ${_nextContactId - 1}' : name.trim(),
      pskHex: CsemCodec.keyToHex(key),
      fingerprint: fp,
      note: note.trim(),
    );
    contacts.add(c);
    _codecs[c.id] = CsemCodec(key);
    activeContact = c;
    await _persistContacts();
    notifyListeners();
    return c;
  }

  Future<void> selectContact(int id) async {
    final found = contacts.where((c) => c.id == id);
    if (found.isEmpty) return;
    activeContact = found.first;
    await _persistContacts();
    notifyListeners();
  }

  Future<void> deleteContact(int id) async {
    if (contacts.length <= 1) return;
    contacts.removeWhere((c) => c.id == id);
    _codecs.remove(id);
    allMessages.removeWhere((m) => m.contactId == id);
    if (activeContact?.id == id && contacts.isNotEmpty) {
      activeContact = contacts.first;
    }
    await _persistContacts();
    notifyListeners();
  }

  Future<void> updateActiveKeyHex(String hex) async {
    final key = CsemCodec.keyFromHex(hex);
    final c = CsemCodec(key);
    if (activeContact == null) {
      await addContact(name: 'cm5', pskHex: CsemCodec.keyToHex(key));
      return;
    }
    final old = activeContact!;
    final updated = Contact(
      id: old.id,
      name: old.name,
      pskHex: CsemCodec.keyToHex(key),
      fingerprint: c.fingerprint,
      note: old.note,
    );
    final idx = contacts.indexWhere((x) => x.id == old.id);
    if (idx >= 0) contacts[idx] = updated;
    _codecs[old.id] = c;
    activeContact = updated;
    await _persistContacts();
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
    statusDetail = 'connecting $bridgeHost:$bridgePort…';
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
          statusDetail = 'wifi error: $e';
          connected = false;
          notifyListeners();
        },
        onDone: () {
          statusDetail = 'wifi bridge disconnected';
          connected = false;
          notifyListeners();
        },
      );
      connected = true;
      statusDetail = 'wifi $bridgeHost:$bridgePort';
      notifyListeners();
      return true;
    } catch (_) {
      statusDetail = 'join "CSEM-LoRa-Bridge" ($bridgeHost:$bridgePort)';
      connected = false;
      notifyListeners();
      return false;
    }
  }

  Future<bool> connectBleBridge() async {
    await disconnect();
    statusDetail = 'requesting bluetooth…';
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
        statusDetail = 'bluetooth permission denied';
        notifyListeners();
        return false;
      }
    }

    try {
      final state = await FlutterBluePlus.adapterState.first;
      if (state != BluetoothAdapterState.on) {
        statusDetail = 'turn on bluetooth';
        notifyListeners();
        return false;
      }

      statusDetail = 'scanning for $bleDeviceName…';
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
        statusDetail = '$bleDeviceName not found';
        notifyListeners();
        return false;
      }

      final dev = found!;
      statusDetail = 'connecting $bleDeviceName…';
      notifyListeners();
      await dev.connect(timeout: const Duration(seconds: 10));
      _bleDevice = dev;

      _bleConnSub = dev.connectionState.listen((s) {
        if (s == BluetoothConnectionState.disconnected) {
          connected = false;
          statusDetail = 'ble disconnected';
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
        statusDetail = 'nus service missing';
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
      statusDetail = 'ble $bleDeviceName (mtu ${_bleChunkSize + 3})';
      notifyListeners();
      return true;
    } catch (e) {
      statusDetail = 'ble error: $e';
      connected = false;
      notifyListeners();
      return false;
    }
  }

  Future<bool> connectFirstUsb() async {
    await disconnect();
    final devices = await UsbSerial.listDevices();
    if (devices.isEmpty) {
      statusDetail = 'no usb-otg radio found';
      notifyListeners();
      return false;
    }

    final dev = devices.first;
    final port = await dev.create();
    if (port == null || !(await port.open())) {
      statusDetail = 'failed to open usb port';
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
        statusDetail = 'usb error: $e';
        connected = false;
        notifyListeners();
      },
      onDone: () {
        statusDetail = 'usb disconnected';
        connected = false;
        notifyListeners();
      },
    );

    connected = true;
    statusDetail = 'usb ${dev.productName ?? 'esp32-s3'} @ $_uartBaud';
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
    int? matchedId;
    DecodedPacket? pkt;

    // Try active contact first
    if (activeContact != null) {
      final ac = _codecs[activeContact!.id];
      if (ac != null) {
        final d = await ac.decodePacket(raw);
        if (d != null) {
          matchedId = activeContact!.id;
          pkt = d;
        }
      }
    }
    if (pkt == null) {
      for (final entry in _codecs.entries) {
        if (entry.key == activeContact?.id) continue;
        final d = await entry.value.decodePacket(raw);
        if (d != null) {
          matchedId = entry.key;
          pkt = d;
          break;
        }
      }
    }

    if (pkt == null || matchedId == null) {
      badTagCount++;
      notifyListeners();
      return;
    }

    rxPackets++;
    final c = _codecs[matchedId]!;
    if (pkt.pktType == pktAck || pkt.pktType == pktNack) {
      if (pkt.pktType == pktAck) acksReceived++;
      final k = '$matchedId:${pkt.msgId}:${pkt.chunkIdx}';
      final waiter = _ackWaiters.remove(k);
      if (waiter != null && !waiter.isCompleted) {
        waiter.complete(pkt.pktType);
      }
      notifyListeners();
      return;
    }

    final ack = await c.encodeAck(pkt.msgId, pkt.chunkIdx);
    await _writeFrame(ack);

    final rkey = '$matchedId:${pkt.msgId}';
    final seen = _seenChunks.putIfAbsent(rkey, () => <int>{});
    if (seen.contains(pkt.chunkIdx)) return;
    seen.add(pkt.chunkIdx);

    final r = _reassembly.putIfAbsent(
      rkey,
      () => _Reassembly(matchedId!, pkt!.pktType, pkt.totalChunks),
    );
    r.chunks[pkt.chunkIdx] = pkt.data;
    if (r.chunks.length < r.total) return;

    final out = BytesBuilder(copy: false);
    for (var i = 0; i < r.total; i++) {
      out.add(r.chunks[i]!);
    }
    final full = out.toBytes();
    _reassembly.remove(rkey);

    if (r.pktType == pktDataText) {
      allMessages.add(ChatMessage(
        id: _localId++,
        contactId: matchedId,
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
      allMessages.add(ChatMessage(
        id: _localId++,
        contactId: matchedId,
        msgId: pkt.msgId,
        isOut: false,
        isImage: true,
        body: 'webp · ${(full.length / 1024).toStringAsFixed(1)} kb',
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
      statusDetail = 'send error: $e';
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
    final c = _codecs[msg.contactId];
    if (c == null) return false;
    final key = '${msg.contactId}:${msg.msgId}:$idx';

    for (var attempt = 1; attempt <= _maxRetries; attempt++) {
      final waiter = Completer<int>();
      _ackWaiters[key] = waiter;
      msg.progress = total > 1 ? '${idx + 1}/$total' : '';
      if (attempt > 1) {
        msg.progress = '${msg.progress} · r${attempt - 1}'.trim();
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
    final cid = activeContact?.id ?? 0;
    final msgId = _nextMsgId = (_nextMsgId + 1) & 0xFFFF;
    final msg = ChatMessage(
      id: _localId++,
      contactId: cid,
      msgId: msgId,
      isOut: true,
      isImage: false,
      body: text,
      status: MsgStatus.sending,
    );
    allMessages.add(msg);
    notifyListeners();

    if (!connected || codec == null) {
      msg.status = MsgStatus.failed;
      msg.progress = codec == null ? 'no key' : 'offline';
      notifyListeners();
      return;
    }

    final chunks = chunkBytes(Uint8List.fromList(utf8.encode(text)));
    for (var i = 0; i < chunks.length; i++) {
      if (!await _sendChunk(msg, pktDataText, i, chunks.length, chunks[i])) {
        msg.status = MsgStatus.failed;
        msg.progress = 'no ack';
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
    final cid = activeContact?.id ?? 0;
    final msgId = _nextMsgId = (_nextMsgId + 1) & 0xFFFF;
    final msg = ChatMessage(
      id: _localId++,
      contactId: cid,
      msgId: msgId,
      isOut: true,
      isImage: true,
      body: 'webp · q$qUsed · ${(webp.length / 1024).toStringAsFixed(1)} kb',
      imagePath: local.path,
      status: MsgStatus.sending,
      progress: '0/${chunks.length}',
    );
    allMessages.add(msg);
    notifyListeners();

    if (!connected || codec == null) {
      msg.status = MsgStatus.failed;
      msg.progress = codec == null ? 'no key' : 'offline';
      notifyListeners();
      return;
    }

    for (var i = 0; i < chunks.length; i++) {
      if (!await _sendChunk(msg, pktDataImg, i, chunks.length, chunks[i])) {
        msg.status = MsgStatus.failed;
        msg.progress = 'c${i + 1}/${chunks.length}';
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
    if (!connected || _codecs[msg.contactId] == null) {
      msg.status = MsgStatus.failed;
      msg.progress = _codecs[msg.contactId] == null ? 'no key' : 'offline';
      notifyListeners();
      return;
    }

    msg.status = MsgStatus.sending;
    msg.progress = 'retry';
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
      msg.progress = 'missing';
      notifyListeners();
      return;
    }

    final chunks = chunkBytes(data);
    for (var i = 0; i < chunks.length; i++) {
      if (!await _sendChunk(msg, pktType, i, chunks.length, chunks[i])) {
        msg.status = MsgStatus.failed;
        msg.progress = 'no ack';
        notifyListeners();
        return;
      }
    }
    msg.status = MsgStatus.sent;
    msg.progress = '';
    notifyListeners();
  }

  void clearHistory() {
    final cid = activeContact?.id;
    if (cid == null) return;
    allMessages.removeWhere((m) => m.contactId == cid);
    notifyListeners();
  }

  @override
  void dispose() {
    disconnect();
    super.dispose();
  }
}
