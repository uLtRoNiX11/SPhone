import 'dart:io';

import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:image_picker/image_picker.dart';

import 'csem_transport.dart';
import 'lora_core.dart';

void main() {
  WidgetsFlutterBinding.ensureInitialized();
  runApp(const CsemApp());
}

class CsemApp extends StatelessWidget {
  const CsemApp({super.key});

  @override
  Widget build(BuildContext context) {
    const black = Color(0xFF000000);
    const surface = Color(0xFF0A0A0A);
    const border = Color(0xFF262626);
    const white = Color(0xFFFFFFFF);

    return MaterialApp(
      title: 'csem.',
      debugShowCheckedModeBanner: false,
      theme: ThemeData(
        brightness: Brightness.dark,
        fontFamily: 'GeistMono',
        scaffoldBackgroundColor: black,
        canvasColor: black,
        colorScheme: const ColorScheme.dark(
          primary: white,
          onPrimary: black,
          secondary: white,
          onSecondary: black,
          surface: surface,
          onSurface: white,
          outline: border,
        ),
        appBarTheme: const AppBarTheme(
          backgroundColor: black,
          foregroundColor: white,
          elevation: 0,
          scrolledUnderElevation: 0,
        ),
        filledButtonTheme: FilledButtonThemeData(
          style: FilledButton.styleFrom(
            backgroundColor: white,
            foregroundColor: black,
            textStyle: const TextStyle(
              fontFamily: 'GeistMono',
              fontWeight: FontWeight.w700,
              fontSize: 12.5,
            ),
            shape:
                RoundedRectangleBorder(borderRadius: BorderRadius.circular(8)),
          ),
        ),
        outlinedButtonTheme: OutlinedButtonThemeData(
          style: OutlinedButton.styleFrom(
            foregroundColor: white,
            side: const BorderSide(color: Color(0xFF333333)),
            textStyle: const TextStyle(
              fontFamily: 'GeistMono',
              fontWeight: FontWeight.w600,
              fontSize: 12,
            ),
            shape:
                RoundedRectangleBorder(borderRadius: BorderRadius.circular(8)),
          ),
        ),
        segmentedButtonTheme: SegmentedButtonThemeData(
          style: ButtonStyle(
            backgroundColor: WidgetStateProperty.resolveWith((states) {
              if (states.contains(WidgetState.selected)) return white;
              return const Color(0xFF111111);
            }),
            foregroundColor: WidgetStateProperty.resolveWith((states) {
              if (states.contains(WidgetState.selected)) return black;
              return white;
            }),
            side: WidgetStateProperty.all(
                const BorderSide(color: Color(0xFF333333))),
            textStyle: WidgetStateProperty.all(
              const TextStyle(
                fontFamily: 'GeistMono',
                fontWeight: FontWeight.w600,
                fontSize: 12,
              ),
            ),
          ),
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
  bool _showContacts = false;

  @override
  void initState() {
    super.initState();
    _transport.addListener(_onUpdate);
    _transport.init();
  }

  void _onUpdate() {
    if (!mounted) return;
    setState(() {});
    if (!_showContacts) {
      WidgetsBinding.instance.addPostFrameCallback((_) {
        if (_scroll.hasClients) {
          _scroll.animateTo(
            _scroll.position.maxScrollExtent,
            duration: const Duration(milliseconds: 160),
            curve: Curves.easeOut,
          );
        }
      });
    }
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

  void _openImageViewer(String path, String caption) {
    Navigator.of(context).push(
      MaterialPageRoute(
        fullscreenDialog: true,
        builder: (_) => ImageViewerPage(imagePath: path, caption: caption),
      ),
    );
  }

  void _openAddContactDialog() {
    final nameCtrl = TextEditingController();
    final keyCtrl = TextEditingController();
    final noteCtrl = TextEditingController();
    String? err;

    showModalBottomSheet(
      context: context,
      isScrollControlled: true,
      backgroundColor: const Color(0xFF0A0A0A),
      shape: const RoundedRectangleBorder(
        borderRadius: BorderRadius.vertical(top: Radius.circular(16)),
        side: BorderSide(color: Color(0xFF262626)),
      ),
      builder: (ctx) => StatefulBuilder(
        builder: (ctx, setSheet) => Padding(
          padding: EdgeInsets.fromLTRB(
              18, 18, 18, MediaQuery.of(ctx).viewInsets.bottom + 24),
          child: Column(
            mainAxisSize: MainAxisSize.min,
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: [
              const Text('new contact.',
                  style: TextStyle(
                      fontSize: 17,
                      fontWeight: FontWeight.w700,
                      letterSpacing: -0.5)),
              const SizedBox(height: 12),
              _darkInput(nameCtrl, 'device name (e.g. cm5 / phone 2)'),
              const SizedBox(height: 8),
              _darkInput(noteCtrl, 'note (optional)'),
              const SizedBox(height: 8),
              _darkInput(keyCtrl, '64-hex ChaCha20-Poly1305 key'),
              if (err != null) ...[
                const SizedBox(height: 6),
                Text(err!,
                    style: const TextStyle(
                        color: Color(0xFFCCCCCC), fontSize: 11)),
              ],
              const SizedBox(height: 10),
              OutlinedButton(
                onPressed: () {
                  final k = CsemCodec.generateKey();
                  keyCtrl.text = CsemCodec.keyToHex(k);
                  setSheet(() => err =
                      'fp: ${CsemCodec(k).fingerprint} — copy key to peer');
                },
                child: const Text('generate new key'),
              ),
              const SizedBox(height: 8),
              FilledButton(
                onPressed: () async {
                  try {
                    await _transport.addContact(
                      name: nameCtrl.text,
                      pskHex: keyCtrl.text,
                      note: noteCtrl.text,
                    );
                    if (ctx.mounted) Navigator.pop(ctx);
                    if (mounted) setState(() => _showContacts = false);
                  } catch (e) {
                    setSheet(() => err = 'invalid key: $e');
                  }
                },
                child: const Text('add contact'),
              ),
            ],
          ),
        ),
      ),
    );
  }

  Widget _darkInput(TextEditingController c, String label) => TextField(
        controller: c,
        style: const TextStyle(fontSize: 12.5, color: Colors.white),
        decoration: InputDecoration(
          labelText: label,
          labelStyle: const TextStyle(color: Color(0xFF777777), fontSize: 12),
          filled: true,
          fillColor: const Color(0xFF111111),
          contentPadding:
              const EdgeInsets.symmetric(horizontal: 12, vertical: 11),
          enabledBorder: OutlineInputBorder(
            borderRadius: BorderRadius.circular(8),
            borderSide: const BorderSide(color: Color(0xFF2E2E2E)),
          ),
          focusedBorder: OutlineInputBorder(
            borderRadius: BorderRadius.circular(8),
            borderSide: const BorderSide(color: Colors.white),
          ),
        ),
      );

  void _openInfoSheet() {
    final keyCtrl = TextEditingController();
    final hostCtrl = TextEditingController(text: _transport.bridgeHost);
    final portCtrl =
        TextEditingController(text: _transport.bridgePort.toString());
    LinkMode selectedMode = _transport.mode;

    showModalBottomSheet(
      context: context,
      isScrollControlled: true,
      backgroundColor: const Color(0xFF0A0A0A),
      shape: const RoundedRectangleBorder(
        borderRadius: BorderRadius.vertical(top: Radius.circular(16)),
        side: BorderSide(color: Color(0xFF262626)),
      ),
      builder: (ctx) => StatefulBuilder(
        builder: (ctx, setSheetState) => SingleChildScrollView(
          padding: EdgeInsets.fromLTRB(
              18, 18, 18, MediaQuery.of(ctx).viewInsets.bottom + 24),
          child: Column(
            mainAxisSize: MainAxisSize.min,
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: [
              const Text('link & security.',
                  style: TextStyle(
                      fontSize: 17,
                      fontWeight: FontWeight.w700,
                      letterSpacing: -0.5)),
              const SizedBox(height: 10),
              _infoRow('contact', _transport.activeContact?.name ?? 'none'),
              _infoRow('fingerprint', _transport.fingerprint),
              _infoRow('cipher', 'ChaCha20-Poly1305'),
              _infoRow('radio', '433 mhz · sf7 · bw125'),
              _infoRow('link', _transport.statusDetail),
              _infoRow('tx / rx / ack',
                  '${_transport.txPackets} / ${_transport.rxPackets} / ${_transport.acksReceived}'),
              _infoRow('retry / bad',
                  '${_transport.retriesTotal} / ${_transport.badTagCount}'),
              if (_transport.activeContact != null) ...[
                const SizedBox(height: 8),
                OutlinedButton(
                  onPressed: () {
                    Clipboard.setData(
                      ClipboardData(text: _transport.activeContact!.pskHex),
                    );
                    ScaffoldMessenger.of(context).showSnackBar(
                      const SnackBar(content: Text('contact key copied')),
                    );
                  },
                  child: const Text('copy contact key hex'),
                ),
              ],
              const SizedBox(height: 12),
              SegmentedButton<LinkMode>(
                segments: const [
                  ButtonSegment(
                    value: LinkMode.wifi,
                    icon: Icon(Icons.wifi_rounded, size: 15),
                    label: Text('wi-fi'),
                  ),
                  ButtonSegment(
                    value: LinkMode.ble,
                    icon: Icon(Icons.bluetooth_rounded, size: 15),
                    label: Text('ble'),
                  ),
                  ButtonSegment(
                    value: LinkMode.usb,
                    icon: Icon(Icons.usb_rounded, size: 15),
                    label: Text('usb'),
                  ),
                ],
                selected: {selectedMode},
                onSelectionChanged: (s) =>
                    setSheetState(() => selectedMode = s.first),
              ),
              if (selectedMode == LinkMode.ble) ...[
                const SizedBox(height: 8),
                const Text(
                  'connects to "CSEM-LoRa-BLE" (~10–50m hop), relaying over 433 mhz lora for km range.',
                  style: TextStyle(color: Color(0xFF888888), fontSize: 11),
                ),
              ],
              if (selectedMode == LinkMode.wifi) ...[
                const SizedBox(height: 8),
                const Text(
                  'join "CSEM-LoRa-Bridge" (pass: csem-lora-433) then connect.',
                  style: TextStyle(color: Color(0xFF888888), fontSize: 11),
                ),
                const SizedBox(height: 8),
                Row(
                  children: [
                    Expanded(flex: 3, child: _darkInput(hostCtrl, 'bridge ip')),
                    const SizedBox(width: 8),
                    Expanded(flex: 2, child: _darkInput(portCtrl, 'port')),
                  ],
                ),
              ],
              const SizedBox(height: 10),
              FilledButton(
                onPressed: () async {
                  final port =
                      int.tryParse(portCtrl.text.trim()) ?? defaultBridgePort;
                  await _transport.saveConnectionSettings(
                    newMode: selectedMode,
                    host: hostCtrl.text,
                    port: port,
                  );
                  if (ctx.mounted) Navigator.pop(ctx);
                },
                child: Text(switch (selectedMode) {
                  LinkMode.wifi => 'connect wi-fi bridge',
                  LinkMode.ble => 'scan & connect ble',
                  LinkMode.usb => 'connect usb-otg',
                }),
              ),
              const SizedBox(height: 12),
              _darkInput(keyCtrl, 'replace active key (64 hex chars)'),
              const SizedBox(height: 8),
              Row(
                children: [
                  Expanded(
                    child: OutlinedButton(
                      onPressed: () async {
                        try {
                          await _transport.updateActiveKeyHex(keyCtrl.text);
                          if (ctx.mounted) Navigator.pop(ctx);
                        } catch (e) {
                          if (ctx.mounted) {
                            ScaffoldMessenger.of(ctx).showSnackBar(
                                SnackBar(content: Text('invalid key: $e')));
                          }
                        }
                      },
                      child: const Text('save key'),
                    ),
                  ),
                  const SizedBox(width: 8),
                  Expanded(
                    child: OutlinedButton(
                      onPressed: () {
                        Navigator.pop(ctx);
                        _transport.sendText('ping');
                      },
                      child: const Text('ping'),
                    ),
                  ),
                  const SizedBox(width: 8),
                  OutlinedButton(
                    onPressed: () {
                      _transport.clearHistory();
                      Navigator.pop(ctx);
                    },
                    child: const Text('clear'),
                  ),
                ],
              ),
              if (_transport.contacts.length > 1 &&
                  _transport.activeContact != null) ...[
                const SizedBox(height: 8),
                OutlinedButton(
                  onPressed: () async {
                    await _transport
                        .deleteContact(_transport.activeContact!.id);
                    if (ctx.mounted) Navigator.pop(ctx);
                  },
                  child: Text(
                      'delete contact (${_transport.activeContact!.name})'),
                ),
              ],
            ],
          ),
        ),
      ),
    );
  }

  Widget _infoRow(String k, String v) => Padding(
        padding: const EdgeInsets.symmetric(vertical: 2.5),
        child: Row(
          mainAxisAlignment: MainAxisAlignment.spaceBetween,
          children: [
            Text(k,
                style: const TextStyle(color: Color(0xFF777777), fontSize: 11.5)),
            Flexible(
              child: Text(v,
                  textAlign: TextAlign.end,
                  style: const TextStyle(color: Colors.white, fontSize: 11.5)),
            ),
          ],
        ),
      );

  @override
  Widget build(BuildContext context) {
    final ok = _transport.connected;
    final modeTag = switch (_transport.mode) {
      LinkMode.wifi => 'wi-fi',
      LinkMode.ble => 'ble',
      LinkMode.usb => 'usb',
    };
    final activeName = _transport.activeContact?.name ?? 'csem.';

    return Scaffold(
      appBar: AppBar(
        bottom: PreferredSize(
          preferredSize: const Size.fromHeight(1),
          child: Container(height: 1, color: const Color(0xFF222222)),
        ),
        leading: IconButton(
          icon: Icon(
            _showContacts ? Icons.arrow_back_rounded : Icons.people_outline_rounded,
          ),
          tooltip: 'contacts',
          onPressed: () => setState(() => _showContacts = !_showContacts),
        ),
        title: Column(
          children: [
            Text(
              _showContacts ? 'contacts.' : activeName,
              style: const TextStyle(
                fontSize: 16.5,
                fontWeight: FontWeight.w700,
                letterSpacing: -0.4,
              ),
            ),
            Row(
              mainAxisSize: MainAxisSize.min,
              children: [
                Icon(Icons.circle,
                    size: 7,
                    color: ok ? Colors.white : const Color(0xFF555555)),
                const SizedBox(width: 5),
                Text(
                  ok
                      ? '$modeTag · ${_transport.fingerprint}'
                      : '$modeTag · offline',
                  style:
                      const TextStyle(fontSize: 10.5, color: Color(0xFF888888)),
                ),
              ],
            ),
          ],
        ),
        centerTitle: true,
        actions: [
          IconButton(
            icon: const Icon(Icons.security_rounded, size: 21),
            tooltip: 'link & security',
            onPressed: _openInfoSheet,
          ),
        ],
      ),
      body: _showContacts ? _buildContactsView() : _buildChatView(ok),
    );
  }

  Widget _buildContactsView() {
    return ListView(
      padding: const EdgeInsets.all(14),
      children: [
        Row(
          mainAxisAlignment: MainAxisAlignment.spaceBetween,
          children: [
            Text('${_transport.contacts.length} device(s)',
                style:
                    const TextStyle(color: Color(0xFF777777), fontSize: 12)),
            FilledButton.icon(
              onPressed: _openAddContactDialog,
              icon: const Icon(Icons.add, size: 16),
              label: const Text('add'),
            ),
          ],
        ),
        const SizedBox(height: 12),
        if (_transport.contacts.isEmpty)
          const Padding(
            padding: EdgeInsets.only(top: 48),
            child: Center(
              child: Text('no contacts yet. tap + add.',
                  style: TextStyle(color: Color(0xFF777777), fontSize: 12.5)),
            ),
          ),
        for (final c in _transport.contacts)
          Padding(
            padding: const EdgeInsets.only(bottom: 8),
            child: InkWell(
              borderRadius: BorderRadius.circular(10),
              onTap: () async {
                await _transport.selectContact(c.id);
                setState(() => _showContacts = false);
              },
              child: Container(
                padding: const EdgeInsets.all(13),
                decoration: BoxDecoration(
                  color: const Color(0xFF0A0A0A),
                  borderRadius: BorderRadius.circular(10),
                  border: Border.all(
                    color: _transport.activeContact?.id == c.id
                        ? Colors.white
                        : const Color(0xFF262626),
                  ),
                ),
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Row(
                      mainAxisAlignment: MainAxisAlignment.spaceBetween,
                      children: [
                        Text(
                          '${_transport.activeContact?.id == c.id ? "● " : ""}${c.name}',
                          style: const TextStyle(
                              fontWeight: FontWeight.w700, fontSize: 13.5),
                        ),
                        Text(c.fingerprint,
                            style: const TextStyle(
                                color: Color(0xFF777777), fontSize: 11)),
                      ],
                    ),
                    const SizedBox(height: 4),
                    Text(
                      _transport.lastPreviewFor(c.id),
                      maxLines: 1,
                      overflow: TextOverflow.ellipsis,
                      style: const TextStyle(
                          color: Color(0xFF888888), fontSize: 11.5),
                    ),
                  ],
                ),
              ),
            ),
          ),
      ],
    );
  }

  Widget _buildChatView(bool ok) {
    final msgs = _transport.messages;
    return Column(
      children: [
        if (!ok || _transport.codec == null)
          GestureDetector(
            onTap: _transport.codec == null
                ? _openAddContactDialog
                : _openInfoSheet,
            child: Container(
              width: double.infinity,
              decoration: const BoxDecoration(
                color: Color(0xFF141414),
                border: Border(bottom: BorderSide(color: Color(0xFF333333))),
              ),
              padding: const EdgeInsets.symmetric(horizontal: 14, vertical: 8),
              child: Text(
                _transport.codec == null
                    ? 'no contact key — tap here to add a device.'
                    : '${_transport.statusDetail} — tap to connect.',
                style:
                    const TextStyle(color: Color(0xFFCCCCCC), fontSize: 11.5),
              ),
            ),
          ),
        Expanded(
          child: msgs.isEmpty
              ? Center(
                  child: Column(
                    mainAxisSize: MainAxisSize.min,
                    children: [
                      const Text('csem.',
                          style: TextStyle(
                              fontSize: 28,
                              fontWeight: FontWeight.w700,
                              letterSpacing: -1)),
                      const SizedBox(height: 6),
                      Text(
                        'off-grid. encrypted.\nfp ${_transport.fingerprint}',
                        textAlign: TextAlign.center,
                        style: const TextStyle(
                            color: Color(0xFF777777), fontSize: 12),
                      ),
                      const SizedBox(height: 16),
                      OutlinedButton(
                        onPressed: () => _transport.sendText('ping'),
                        child: const Text('send test ping'),
                      ),
                    ],
                  ),
                )
              : ListView.builder(
                  controller: _scroll,
                  padding:
                      const EdgeInsets.symmetric(horizontal: 10, vertical: 10),
                  itemCount: msgs.length,
                  itemBuilder: (_, i) {
                    final m = msgs[i];
                    return _Bubble(
                      msg: m,
                      onRetry: () => _transport.retryMessage(m),
                      onOpenImage: _openImageViewer,
                    );
                  },
                ),
        ),
        Container(
          padding: const EdgeInsets.fromLTRB(10, 8, 10, 12),
          decoration: const BoxDecoration(
            color: Color(0xFF000000),
            border: Border(top: BorderSide(color: Color(0xFF222222))),
          ),
          child: SafeArea(
            top: false,
            child: Row(
              children: [
                IconButton(
                  onPressed: _pickImage,
                  icon: const Icon(Icons.image_outlined, size: 20),
                  style: IconButton.styleFrom(
                    backgroundColor: const Color(0xFF111111),
                    foregroundColor: Colors.white,
                    side: const BorderSide(color: Color(0xFF2E2E2E)),
                    shape: RoundedRectangleBorder(
                        borderRadius: BorderRadius.circular(10)),
                    minimumSize: const Size(44, 44),
                  ),
                ),
                const SizedBox(width: 8),
                Expanded(
                  child: TextField(
                    controller: _controller,
                    onSubmitted: (_) => _sendText(),
                    style: const TextStyle(fontSize: 13.5, color: Colors.white),
                    decoration: InputDecoration(
                      hintText: 'message…',
                      hintStyle: const TextStyle(color: Color(0xFF666666)),
                      filled: true,
                      fillColor: const Color(0xFF0D0D0D),
                      contentPadding: const EdgeInsets.symmetric(
                          horizontal: 14, vertical: 11),
                      enabledBorder: OutlineInputBorder(
                        borderRadius: BorderRadius.circular(10),
                        borderSide: const BorderSide(color: Color(0xFF2E2E2E)),
                      ),
                      focusedBorder: OutlineInputBorder(
                        borderRadius: BorderRadius.circular(10),
                        borderSide: const BorderSide(color: Colors.white),
                      ),
                    ),
                  ),
                ),
                const SizedBox(width: 8),
                IconButton(
                  onPressed: _sendText,
                  icon: const Icon(Icons.arrow_upward_rounded, size: 21),
                  style: IconButton.styleFrom(
                    backgroundColor: Colors.white,
                    foregroundColor: Colors.black,
                    shape: RoundedRectangleBorder(
                        borderRadius: BorderRadius.circular(10)),
                    minimumSize: const Size(44, 44),
                  ),
                ),
              ],
            ),
          ),
        ),
      ],
    );
  }
}

class ImageViewerPage extends StatelessWidget {
  final String imagePath;
  final String caption;
  const ImageViewerPage({
    super.key,
    required this.imagePath,
    required this.caption,
  });

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      backgroundColor: Colors.black,
      appBar: AppBar(
        title: const Text('image.',
            style: TextStyle(fontWeight: FontWeight.w700, fontSize: 16)),
        bottom: PreferredSize(
          preferredSize: const Size.fromHeight(1),
          child: Container(height: 1, color: const Color(0xFF222222)),
        ),
      ),
      body: Column(
        children: [
          Expanded(
            child: InteractiveViewer(
              minScale: 1,
              maxScale: 5,
              child: Center(
                child: Image.file(
                  File(imagePath),
                  fit: BoxFit.contain,
                ),
              ),
            ),
          ),
          Container(
            width: double.infinity,
            padding: const EdgeInsets.all(14),
            decoration: const BoxDecoration(
              color: Colors.black,
              border: Border(top: BorderSide(color: Color(0xFF222222))),
            ),
            child: Text(caption,
                textAlign: TextAlign.center,
                style:
                    const TextStyle(color: Color(0xFF888888), fontSize: 11.5)),
          ),
        ],
      ),
    );
  }
}

class _Bubble extends StatelessWidget {
  final ChatMessage msg;
  final VoidCallback onRetry;
  final void Function(String path, String caption) onOpenImage;
  const _Bubble({
    required this.msg,
    required this.onRetry,
    required this.onOpenImage,
  });

  @override
  Widget build(BuildContext context) {
    final isOut = msg.isOut;
    final fg = isOut ? Colors.black : const Color(0xFFF5F5F5);
    final metaFg =
        isOut ? const Color(0x99000000) : const Color(0xFF737373);
    final time =
        '${msg.timestamp.hour.toString().padLeft(2, '0')}:${msg.timestamp.minute.toString().padLeft(2, '0')}';
    final statusTxt = switch (msg.status) {
      MsgStatus.sending => '$time · sending ${msg.progress}',
      MsgStatus.sent => '$time · ✓ ack',
      MsgStatus.failed => '$time · fail (${msg.progress})',
      MsgStatus.received => '$time · e2ee',
    };

    return Align(
      alignment: isOut ? Alignment.centerRight : Alignment.centerLeft,
      child: Container(
        margin: const EdgeInsets.symmetric(vertical: 3),
        padding: const EdgeInsets.symmetric(horizontal: 13, vertical: 9),
        constraints: BoxConstraints(
          maxWidth: MediaQuery.of(context).size.width * 0.80,
        ),
        decoration: BoxDecoration(
          color: isOut ? Colors.white : const Color(0xFF111111),
          border: isOut ? null : Border.all(color: const Color(0xFF262626)),
          borderRadius: BorderRadius.only(
            topLeft: const Radius.circular(14),
            topRight: const Radius.circular(14),
            bottomLeft: Radius.circular(isOut ? 14 : 3),
            bottomRight: Radius.circular(isOut ? 3 : 14),
          ),
        ),
        child: Column(
          crossAxisAlignment:
              isOut ? CrossAxisAlignment.end : CrossAxisAlignment.start,
          children: [
            if (msg.isImage && msg.imagePath != null) ...[
              GestureDetector(
                onTap: () => onOpenImage(msg.imagePath!, msg.body),
                child: ClipRRect(
                  borderRadius: BorderRadius.circular(8),
                  child: Image.file(
                    File(msg.imagePath!),
                    width: 210,
                    fit: BoxFit.contain,
                  ),
                ),
              ),
              const SizedBox(height: 4),
            ],
            Text(
              msg.isImage ? '${msg.body} · tap to open' : msg.body,
              style: TextStyle(fontSize: 13, color: fg),
            ),
            const SizedBox(height: 3),
            Text(
              statusTxt,
              style: TextStyle(
                fontSize: 10,
                fontWeight: msg.status == MsgStatus.failed
                    ? FontWeight.w700
                    : FontWeight.w400,
                color: msg.status == MsgStatus.failed ? fg : metaFg,
              ),
            ),
            if (isOut && msg.status == MsgStatus.failed) ...[
              const SizedBox(height: 4),
              GestureDetector(
                onTap: onRetry,
                child: Container(
                  padding:
                      const EdgeInsets.symmetric(horizontal: 9, vertical: 3),
                  decoration: BoxDecoration(
                    color: Colors.black,
                    borderRadius: BorderRadius.circular(6),
                  ),
                  child: const Text(
                    'retry',
                    style: TextStyle(
                        fontSize: 10.5,
                        fontWeight: FontWeight.w600,
                        color: Colors.white),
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
