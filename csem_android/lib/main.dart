import 'dart:io';

import 'package:flutter/material.dart';
import 'package:image_picker/image_picker.dart';

import 'csem_transport.dart';

void main() {
  WidgetsFlutterBinding.ensureInitialized();
  runApp(const CsemApp());
}

class CsemApp extends StatelessWidget {
  const CsemApp({super.key});

  @override
  Widget build(BuildContext context) {
    return MaterialApp(
      title: 'CSEM',
      debugShowCheckedModeBanner: false,
      theme: ThemeData(
        brightness: Brightness.dark,
        scaffoldBackgroundColor: const Color(0xFF0E1116),
        colorScheme: const ColorScheme.dark(
          primary: Color(0xFF2563EB),
          surface: Color(0xFF141921),
        ),
        useMaterial3: true,
      ),
      home: const ChatScreen(),
    );
  }
}

class ChatScreen extends StatefulWidget {
  const ChatScreen({super.key});

  @override
  State<ChatScreen> createState() => _ChatScreenState();
}

class _ChatScreenState extends State<ChatScreen> {
  final _transport = CsemTransport();
  final _controller = TextEditingController();
  final _scroll = ScrollController();
  final _picker = ImagePicker();

  @override
  void initState() {
    super.initState();
    _transport.addListener(_onUpdate);
    _transport.init();
  }

  void _onUpdate() {
    if (!mounted) return;
    setState(() {});
    WidgetsBinding.instance.addPostFrameCallback((_) {
      if (_scroll.hasClients) {
        _scroll.animateTo(
          _scroll.position.maxScrollExtent,
          duration: const Duration(milliseconds: 180),
          curve: Curves.easeOut,
        );
      }
    });
  }

  @override
  void dispose() {
    _transport.removeListener(_onUpdate);
    _transport.dispose();
    _controller.dispose();
    _scroll.dispose();
    super.dispose();
  }

  void _sendText() {
    final text = _controller.text.trim();
    if (text.isEmpty) return;
    _controller.clear();
    _transport.sendText(text);
  }

  Future<void> _pickImage() async {
    final x = await _picker.pickImage(source: ImageSource.gallery);
    if (x != null) await _transport.sendImage(x.path);
  }

  void _openInfoSheet() {
    final keyCtrl = TextEditingController();
    final hostCtrl = TextEditingController(text: _transport.bridgeHost);
    final portCtrl = TextEditingController(text: _transport.bridgePort.toString());
    LinkMode selectedMode = _transport.mode;

    showModalBottomSheet(
      context: context,
      isScrollControlled: true,
      backgroundColor: const Color(0xFF141921),
      shape: const RoundedRectangleBorder(
        borderRadius: BorderRadius.vertical(top: Radius.circular(20)),
      ),
      builder: (ctx) => StatefulBuilder(
        builder: (ctx, setSheetState) => SingleChildScrollView(
          padding: EdgeInsets.fromLTRB(
              20, 18, 20, MediaQuery.of(ctx).viewInsets.bottom + 24),
          child: Column(
            mainAxisSize: MainAxisSize.min,
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: [
              const Text('CSEM Bridge & Security',
                  style: TextStyle(fontSize: 18, fontWeight: FontWeight.w700)),
              const SizedBox(height: 12),
              _infoRow('Key Fingerprint', _transport.fingerprint),
              _infoRow('Cipher', 'ChaCha20-Poly1305 AEAD'),
              _infoRow('Radio', '433 MHz · SF7 · BW 125 kHz · 0x12'),
              _infoRow('Link Status', _transport.statusDetail),
              _infoRow('TX / RX / ACK',
                  '${_transport.txPackets} / ${_transport.rxPackets} / ${_transport.acksReceived}'),
              _infoRow('Retries / BadTag',
                  '${_transport.retriesTotal} / ${_transport.badTagCount}'),
              const SizedBox(height: 14),
              SegmentedButton<LinkMode>(
                segments: const [
                  ButtonSegment(
                    value: LinkMode.wifi,
                    icon: Icon(Icons.wifi_rounded, size: 16),
                    label: Text('Wi-Fi'),
                  ),
                  ButtonSegment(
                    value: LinkMode.ble,
                    icon: Icon(Icons.bluetooth_rounded, size: 16),
                    label: Text('BLE'),
                  ),
                  ButtonSegment(
                    value: LinkMode.usb,
                    icon: Icon(Icons.usb_rounded, size: 16),
                    label: Text('USB'),
                  ),
                ],
                selected: {selectedMode},
                onSelectionChanged: (s) =>
                    setSheetState(() => selectedMode = s.first),
              ),
              if (selectedMode == LinkMode.ble) ...[
                const SizedBox(height: 10),
                const Text(
                  'Connects to nearby ESP32-S3 "CSEM-LoRa-BLE" (~10–50m hop), which relays packets over 433 MHz LoRa for kilometer-scale range.',
                  style: TextStyle(color: Color(0xFF8B949E), fontSize: 11.5),
                ),
              ],
              if (selectedMode == LinkMode.wifi) ...[
                const SizedBox(height: 10),
                const Text(
                  'Connect phone Wi-Fi to "CSEM-LoRa-Bridge" (pass: csem-lora-433), then tap Connect.',
                  style: TextStyle(color: Color(0xFF8B949E), fontSize: 11.5),
                ),
                const SizedBox(height: 8),
                Row(
                  children: [
                    Expanded(
                      flex: 3,
                      child: TextField(
                        controller: hostCtrl,
                        decoration: InputDecoration(
                          labelText: 'Bridge IP',
                          filled: true,
                          fillColor: const Color(0xFF1E2530),
                          border: OutlineInputBorder(
                              borderRadius: BorderRadius.circular(12)),
                        ),
                        style: const TextStyle(fontFamily: 'monospace', fontSize: 13),
                      ),
                    ),
                    const SizedBox(width: 8),
                    Expanded(
                      flex: 2,
                      child: TextField(
                        controller: portCtrl,
                        keyboardType: TextInputType.number,
                        decoration: InputDecoration(
                          labelText: 'Port',
                          filled: true,
                          fillColor: const Color(0xFF1E2530),
                          border: OutlineInputBorder(
                              borderRadius: BorderRadius.circular(12)),
                        ),
                        style: const TextStyle(fontFamily: 'monospace', fontSize: 13),
                      ),
                    ),
                  ],
                ),
              ],
              const SizedBox(height: 10),
              FilledButton(
                onPressed: () async {
                  final port = int.tryParse(portCtrl.text.trim()) ?? defaultBridgePort;
                  await _transport.saveConnectionSettings(
                    newMode: selectedMode,
                    host: hostCtrl.text,
                    port: port,
                  );
                  if (ctx.mounted) Navigator.pop(ctx);
                },
                child: Text(switch (selectedMode) {
                  LinkMode.wifi => 'Connect Wi-Fi Bridge',
                  LinkMode.ble => 'Scan & Connect BLE',
                  LinkMode.usb => 'Connect USB-OTG',
                }),
              ),
              const SizedBox(height: 14),
              TextField(
                controller: keyCtrl,
                decoration: InputDecoration(
                  labelText: 'Paste 64-char PSK hex from CM5 ~/.csem_key',
                  filled: true,
                  fillColor: const Color(0xFF1E2530),
                  border: OutlineInputBorder(
                      borderRadius: BorderRadius.circular(12)),
                ),
                style: const TextStyle(fontFamily: 'monospace', fontSize: 12),
              ),
              const SizedBox(height: 8),
              Row(
                children: [
                  Expanded(
                    child: OutlinedButton(
                      onPressed: () async {
                        try {
                          await _transport.saveKeyHex(keyCtrl.text);
                          if (ctx.mounted) Navigator.pop(ctx);
                        } catch (e) {
                          if (ctx.mounted) {
                            ScaffoldMessenger.of(ctx).showSnackBar(
                                SnackBar(content: Text('Invalid key: $e')));
                          }
                        }
                      },
                      child: const Text('Save Key'),
                    ),
                  ),
                  const SizedBox(width: 8),
                  Expanded(
                    child: OutlinedButton(
                      onPressed: () {
                        Navigator.pop(ctx);
                        _transport.sendText('ping');
                      },
                      child: const Text('Send Ping'),
                    ),
                  ),
                  const SizedBox(width: 8),
                  OutlinedButton(
                    onPressed: () {
                      _transport.clearHistory();
                      Navigator.pop(ctx);
                    },
                    child: const Text('Clear'),
                  ),
                ],
              ),
            ],
          ),
        ),
      ),
    );
  }

  Widget _infoRow(String k, String v) => Padding(
        padding: const EdgeInsets.symmetric(vertical: 3),
        child: Row(
          mainAxisAlignment: MainAxisAlignment.spaceBetween,
          children: [
            Text(k, style: const TextStyle(color: Color(0xFF8B949E), fontSize: 12.5)),
            Flexible(
              child: Text(v,
                  textAlign: TextAlign.end,
                  style: const TextStyle(
                      fontFamily: 'monospace', fontSize: 12)),
            ),
          ],
        ),
      );

  @override
  Widget build(BuildContext context) {
    final ok = _transport.connected;
    final modeTag = switch (_transport.mode) {
      LinkMode.wifi => 'Wi-Fi',
      LinkMode.ble => 'BLE',
      LinkMode.usb => 'USB',
    };
    return Scaffold(
      appBar: AppBar(
        backgroundColor: const Color(0xFF141921),
        elevation: 0,
        title: Column(
          children: [
            const Text('CSEM',
                style: TextStyle(fontSize: 17, fontWeight: FontWeight.w700)),
            Row(
              mainAxisSize: MainAxisSize.min,
              children: [
                Icon(Icons.circle,
                    size: 8,
                    color: ok
                        ? const Color(0xFF3FB950)
                        : const Color(0xFFD29922)),
                const SizedBox(width: 5),
                Text(
                  ok
                      ? '$modeTag · 433 MHz · ${_transport.fingerprint}'
                      : '$modeTag · Offline',
                  style:
                      const TextStyle(fontSize: 11, color: Color(0xFF8B949E)),
                ),
              ],
            ),
          ],
        ),
        centerTitle: true,
        actions: [
          IconButton(
            icon: const Icon(Icons.security_rounded),
            tooltip: 'Bridge & Security Settings',
            onPressed: _openInfoSheet,
          ),
        ],
      ),
      body: Column(
        children: [
          if (!ok || _transport.codec == null)
            Container(
              width: double.infinity,
              color: const Color(0xFF2B2112),
              padding: const EdgeInsets.symmetric(horizontal: 14, vertical: 8),
              child: GestureDetector(
                onTap: _openInfoSheet,
                child: Text(
                  _transport.codec == null
                      ? 'Tap shield icon to paste the 64-char key from CM5 ~/.csem_key.'
                      : '${_transport.statusDetail} — tap to configure / reconnect.',
                  style: const TextStyle(color: Color(0xFFF3C87B), fontSize: 12),
                ),
              ),
            ),
          Expanded(
            child: _transport.messages.isEmpty
                ? Center(
                    child: Column(
                      mainAxisSize: MainAxisSize.min,
                      children: [
                        const Icon(Icons.shield_outlined,
                            size: 56, color: Color(0xFF64748B)),
                        const SizedBox(height: 12),
                        const Text('Off-grid. Encrypted. Yours.',
                            style: TextStyle(
                                fontSize: 18, fontWeight: FontWeight.w700)),
                        const SizedBox(height: 6),
                        Text(
                          'ChaCha20-Poly1305 · $modeTag → 433 MHz LoRa\nFingerprint: ${_transport.fingerprint}',
                          textAlign: TextAlign.center,
                          style: const TextStyle(
                              color: Color(0xFF8B949E), fontSize: 13),
                        ),
                        const SizedBox(height: 16),
                        OutlinedButton(
                          onPressed: () => _transport.sendText('ping'),
                          child: const Text('Send Test Ping'),
                        ),
                      ],
                    ),
                  )
                : ListView.builder(
                    controller: _scroll,
                    padding: const EdgeInsets.symmetric(
                        horizontal: 10, vertical: 10),
                    itemCount: _transport.messages.length,
                    itemBuilder: (_, i) {
                      final m = _transport.messages[i];
                      return _Bubble(
                        msg: m,
                        onRetry: () => _transport.retryMessage(m),
                      );
                    },
                  ),
          ),
          Container(
            padding: const EdgeInsets.fromLTRB(10, 8, 10, 12),
            decoration: const BoxDecoration(
              color: Color(0xFF141921),
              border: Border(top: BorderSide(color: Color(0xFF232A35))),
            ),
            child: SafeArea(
              top: false,
              child: Row(
                children: [
                  IconButton.filledTonal(
                    onPressed: _pickImage,
                    icon: const Icon(Icons.image_outlined),
                    style: IconButton.styleFrom(
                      backgroundColor: const Color(0xFF1E2530),
                      minimumSize: const Size(44, 44),
                    ),
                  ),
                  const SizedBox(width: 8),
                  Expanded(
                    child: TextField(
                      controller: _controller,
                      onSubmitted: (_) => _sendText(),
                      decoration: InputDecoration(
                        hintText: 'Encrypted message…',
                        filled: true,
                        fillColor: const Color(0xFF1E2530),
                        contentPadding: const EdgeInsets.symmetric(
                            horizontal: 16, vertical: 11),
                        border: OutlineInputBorder(
                          borderRadius: BorderRadius.circular(22),
                          borderSide:
                              const BorderSide(color: Color(0xFF303946)),
                        ),
                        enabledBorder: OutlineInputBorder(
                          borderRadius: BorderRadius.circular(22),
                          borderSide:
                              const BorderSide(color: Color(0xFF303946)),
                        ),
                      ),
                    ),
                  ),
                  const SizedBox(width: 8),
                  IconButton.filled(
                    onPressed: _sendText,
                    icon: const Icon(Icons.send_rounded),
                    style: IconButton.styleFrom(
                      backgroundColor: const Color(0xFF2563EB),
                      minimumSize: const Size(44, 44),
                    ),
                  ),
                ],
              ),
            ),
          ),
        ],
      ),
    );
  }
}

class _Bubble extends StatelessWidget {
  final ChatMessage msg;
  final VoidCallback onRetry;
  const _Bubble({required this.msg, required this.onRetry});

  @override
  Widget build(BuildContext context) {
    final isOut = msg.isOut;
    final time =
        '${msg.timestamp.hour.toString().padLeft(2, '0')}:${msg.timestamp.minute.toString().padLeft(2, '0')}';
    final statusTxt = switch (msg.status) {
      MsgStatus.sending => '$time · Sending ${msg.progress}…',
      MsgStatus.sent => '$time · ✓ ACK',
      MsgStatus.failed => '$time · Failed (${msg.progress})',
      MsgStatus.received => '$time · E2EE',
    };

    return Align(
      alignment: isOut ? Alignment.centerRight : Alignment.centerLeft,
      child: Container(
        margin: const EdgeInsets.symmetric(vertical: 3),
        padding: const EdgeInsets.symmetric(horizontal: 13, vertical: 9),
        constraints: BoxConstraints(
          maxWidth: MediaQuery.of(context).size.width * 0.78,
        ),
        decoration: BoxDecoration(
          color: isOut ? const Color(0xFF1F56C2) : const Color(0xFF1B222C),
          border: isOut ? null : Border.all(color: const Color(0xFF28313E)),
          borderRadius: BorderRadius.only(
            topLeft: const Radius.circular(18),
            topRight: const Radius.circular(18),
            bottomLeft: Radius.circular(isOut ? 18 : 4),
            bottomRight: Radius.circular(isOut ? 4 : 18),
          ),
        ),
        child: Column(
          crossAxisAlignment:
              isOut ? CrossAxisAlignment.end : CrossAxisAlignment.start,
          children: [
            if (msg.isImage && msg.imagePath != null) ...[
              ClipRRect(
                borderRadius: BorderRadius.circular(10),
                child: Image.file(
                  File(msg.imagePath!),
                  width: 190,
                  fit: BoxFit.contain,
                ),
              ),
              const SizedBox(height: 4),
            ],
            Text(
              msg.body,
              style: const TextStyle(fontSize: 14.5, color: Colors.white),
            ),
            const SizedBox(height: 3),
            Text(
              statusTxt,
              style: TextStyle(
                fontSize: 10.5,
                color: msg.status == MsgStatus.failed
                    ? const Color(0xFFFFB4AB)
                    : Colors.white70,
              ),
            ),
            if (isOut && msg.status == MsgStatus.failed) ...[
              const SizedBox(height: 4),
              GestureDetector(
                onTap: onRetry,
                child: Container(
                  padding:
                      const EdgeInsets.symmetric(horizontal: 10, vertical: 3),
                  decoration: BoxDecoration(
                    color: const Color(0x33FFB4AB),
                    border: Border.all(color: const Color(0x66FFB4AB)),
                    borderRadius: BorderRadius.circular(10),
                  ),
                  child: const Text(
                    'Tap to retry',
                    style: TextStyle(
                        fontSize: 11,
                        fontWeight: FontWeight.w600,
                        color: Color(0xFFFFD8D3)),
                  ),
                ),
              ),
            ],
          ],
        ),
      ),
    );
  }
}
