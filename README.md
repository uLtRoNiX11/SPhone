# SPhone — CSEM Off-Grid Encrypted LoRa Messenger

> *"Culture should not exist only for those who can afford it."*
>
> An open, intentional, off-grid communication system built around a **Raspberry Pi CM5 handheld** (postmarketOS / Nura edge), an **ESP32-S3 N8R8** radio bridge, a **Semtech SX1278 (Ra-02) 433 MHz LoRa** transceiver, and a **Flutter Android companion app** — delivering end-to-end encrypted text messaging and compressed WebP image transfers with **zero cell towers, zero Wi-Fi, zero feeds, and zero surveillance**.

[![Build CSEM Android MVP APK](https://github.com/uLtRoNiX11/SPhone/actions/workflows/build-android-apk.yml/badge.svg)](https://github.com/uLtRoNiX11/SPhone/actions/workflows/build-android-apk.yml)
![Radio](https://img.shields.io/badge/LoRa-433%20MHz%20SF7%20BW125-0284c7)
![Encryption](https://img.shields.io/badge/Crypto-ChaCha20--Poly1305%20AEAD-16a34a)
![CM5 UI](https://img.shields.io/badge/CM5%20UI-GTK4%20%2B%20Libadwaita-1f56c2)
![Android](https://img.shields.io/badge/Android%20MVP-Flutter%20USB--OTG-0f172a)

---

## Quick Links

- **Full Technical Bring-Up & Troubleshooting Report (PDF):** [`CSEM_Integration_and_Bringup_Report.pdf`](./CSEM_Integration_and_Bringup_Report.pdf)
- **Android Companion MVP APK (GitHub Releases):** [Releases → `csem-mvp-v0.4.0`](https://github.com/uLtRoNiX11/SPhone/releases/tag/csem-mvp-v0.4.0) *(Black theme, Geist Mono, Contacts, Lightbox, BLE + Wi-Fi + USB-OTG)*
- **CI APK Build Workflow:** [`.github/workflows/build-android-apk.yml`](./.github/workflows/build-android-apk.yml)

---

## Project Status

| Subsystem | Status | Details |
| :--- | :--- | :--- |
| **ESP32-S3 N8R8 4-Way Bridge** | **LIVE / Flashing** | Bridges `UART1` (CM5) ↔ **Wi-Fi SoftAP `CSEM-LoRa-Bridge`** ↔ **BLE NUS `CSEM-LoRa-BLE`** ↔ `SX1278` (433 MHz LoRa, `default_8MB` 3MB app partition) |
| **CM5 UART0 Hardware Link** | **LIVE & Verified** | RP1 UART0 enabled via `dtparam=uart0=on` (`/dev/ttyAMA0`, `root:dialout 0660`, IRQ 125); verified live encrypted `[LoRa TX]` packets |
| **CM5 CLI Client (`csem_app.py`)** | **LIVE & Verified** | Stop-and-Wait ARQ, ChaCha20-Poly1305 AEAD, adaptive WebP compression, `/img`, `/ping`, `/status` |
| **CM5 Touchscreen App (`csem_gui.py`)** | **LIVE on Phosh** | Minimalist **black monochrome + `Geist Mono`** GTK4/Libadwaita UI, **multi-device Contacts list**, **Pillow→PNG WebP decoding + full-screen Lightbox viewer** (zoom 2× + save to `~/Pictures`), black **`csem.`** icon |
| **Android Companion MVP (`v0.4.0`)** | **APK Published** | Matching **black monochrome + `Geist Mono`**, **`csem.`** launcher icon, **multi-device Contacts**, **pinch-to-zoom Image Viewer**, plus **BLE + Wi-Fi + USB-OTG** (`22.2 MB`, run `#51653702684`) |
| **Two-Way CM5 ↔ Android Chat** | **LIVE & Verified!** | End-to-end **ChaCha20-Poly1305** encrypted bidirectional messaging & **`✓ ACK`** verified live between CM5 and Android |
| **4G/5G HAT Coexistence** | **Preserved** | Waveshare SIM7600G-H (`/dev/ttyUSB1` GNSS, `ttyUSB2–3` modem) & 3-pin debug console (`/dev/ttyAMA10`) completely untouched |

---

## Why SPhone Exists

SPhone is designed as a physical, practical alternative to addictive, ad-driven, centralized messaging platforms — targeting **rural communities, disaster response, conflict zones, and privacy-first users** who need reliable communication even when cellular and internet infrastructure disappear.

Key design principles:
- **Zero algorithms / zero telemetry:** No cloud backend, no push servers, no tracking, no analytics.
- **Offline-first cryptography:** Authenticated encryption (`ChaCha20-Poly1305` with fresh 96-bit CSPRNG nonces per packet) runs locally on both endpoints.
- **Real-world resilience:** Engineered for imperfect hardware (loose breadboard jumpers, noisy 433 MHz RF) with inter-byte sync recovery timeouts, hardware LoRa CRC, and Stop-and-Wait ACK/NACK retries.
- **Modular hardware bridge:** Treating the ESP32-S3 + SX1278 as a clean binary UART-to-LoRa modem lets **both** the Linux handheld (CM5) and an Android phone share identical firmware and wire framing.

---

## System Architecture

```mermaid
flowchart LR
    subgraph CM5["Raspberry Pi CM5 Handheld (postmarketOS / Nura edge)"]
        UI["csem_gui.py (GTK4 / Libadwaita)\nor csem_app.py (CLI)"]
        CORE["lora_core.py\nChaCha20-Poly1305 + WebP + 200B Chunker"]
        DB["~/.local/share/csem/history.db\n(Offline SQLite)"]
        UART0["/dev/ttyAMA0\nRP1 UART0 · Pins 8 & 10"]
        UI --> CORE
        UI --> DB
        CORE --> UART0
    end

    subgraph BR1["LoRa Bridge #1"]
        ESP1["ESP32-S3 N8R8\ncsem_bridge.ino\nRX1=GPIO18 · TX1=GPIO17"]
        SX1["SX1278 Ra-02\n433 MHz · SF7 · BW 125 kHz\nCR 4/5 · Sync 0x12 · CRC ON"]
        ESP1 <-->|"SPI (10,11,12,13)\nRST=4 · DIO0=2"| SX1
    end

    subgraph BR2["LoRa Bridge #2 (Peer)"]
        SX2["SX1278 Ra-02\n433 MHz"]
        ESP2["ESP32-S3 N8R8\ncsem_bridge.ino"]
        SX2 <-->|"SPI"| ESP2
    end

    subgraph AND["Android Smartphone"]
        APP["CSEM Companion MVP\n(Flutter + usb_serial)\nlora_core.dart"]
    end

    UART0 <-->|"115200 8N1\n[0xAA, 0x55, len, ...]"| ESP1
    SX1 <-->|"433 MHz LoRa RF\n34B–236B AEAD Frames"| SX2
    ESP2 <-->|"USB-OTG Serial\n115200 8N1"| APP
```

> **Note:** On the ESP32-S3 bridge, all human-readable diagnostic logs (`[LoRa TX]`, `[LoRa RX]`, RSSI, SNR) go exclusively to the USB **`Serial`** port (`COM5`), keeping binary UART1 (`Serial1`) frames completely uncorrupted.

---

## Hardware Stack & Verified Pinout (N8R8 Safe Remapping)

### Components
- **Host Handheld:** Raspberry Pi CM5 on CM5 IO Board + Waveshare 7" DSI Display + Waveshare M.2 SIM7600G-H 4G/5G HAT (`USB1` GNSS, `USB2–3` modem/AT control — untouched)
- **Radio Bridge MCU:** ESP32-S3-DevKitC-1 Rev1 — **N8R8** (`QFN56 rev v0.2`, 8 MB Flash, 8 MB embedded **Octal PSRAM**)
- **LoRa Transceiver:** Semtech **SX1278 (Ra-02)** 433 MHz module + 433 MHz antenna

### Wiring Table (Verified Against Top-View N8R8 Diagram)

> **CRITICAL — N8R8 Octal PSRAM Conflict:** GPIOs **35, 36, and 37** are reserved internally by the N8R8's Octal PSRAM. All SPI lines are remapped away from GPIOs 35–37 as shown below.

| Wire ID | Signal / Bus | From | To | Notes |
| :--- | :--- | :--- | :--- | :--- |
| `W-07` | UART0 TX → RX1 | CM5 Header **Pin 8** (GPIO14 TXD) | ESP32-S3 **GPIO 18** (`RX1`) | `115200` baud, `8N1` |
| `W-08` | UART0 RX ← TX1 | CM5 Header **Pin 10** (GPIO15 RXD) | ESP32-S3 **GPIO 17** (`TX1`) | `115200` baud, `8N1` |
| `GND` | Common Ground | CM5 Header **Pin 6 or 9** | ESP32-S3 + Ra-02 `GND` | Required for clean UART logic |
| `W-09` | SPI `SCK` | ESP32-S3 **GPIO 12** | Ra-02 `SCK` | Safe non-PSRAM GPIO |
| `W-10` | SPI `MISO` | ESP32-S3 **GPIO 13** | Ra-02 `MISO` | Safe non-PSRAM GPIO |
| `W-11` | SPI `MOSI` | ESP32-S3 **GPIO 11** | Ra-02 `MOSI` | Safe non-PSRAM GPIO |
| `W-12` | SPI `NSS / CS` | ESP32-S3 **GPIO 10** | Ra-02 `NSS` | Chip select |
| `W-13` | Radio `RST` | ESP32-S3 **GPIO 4** | Ra-02 `RST` | Active-low hardware reset |
| `W-14` | Packet IRQ | ESP32-S3 **GPIO 2** | Ra-02 `DIO0` | RX/TX done interrupt |
| `W-03/05` | Power | **3.3V ONLY** | Ra-02 `VCC` | **NEVER connect 5V to Ra-02!** |

### Hardware Safety Rules
1. **Attach the 433 MHz antenna BEFORE powering on or transmitting** — running the SX1278 PA without a load can damage the module.
2. **Ra-02 is strictly 3.3V** — never wire Pin 2 or Pin 4 (5V) to the Ra-02.
3. **Never feed two 3.3V sources together** — unplug wire `W-03` (CM5 `3.3V`) whenever the ESP32-S3 is plugged into USB.
4. **CM5 Power Advisory (`hwmon hwmon3: Undervoltage detected!`):** The CM5 logs undervoltage warnings with the 7" DSI display + SIM7600G-H HAT active. Use a dedicated regulated **5V/5A USB-C PSU** for portable/standalone operation.

---

## Wire Protocol, Encryption & Reliability

### 1. UART Binary Frame (`CM5 / Android ↔ ESP32-S3`)
```text
[ 0xAA ] [ 0x55 ] [ len (1B, 1..255) ] [ payload (len bytes) ]
```
- State-machine parser drops partial/glitched frames automatically after `1.0 s` (ESP32-S3) / `1.5 s` (CM5 & Android) so loose breadboard wires never hang the link.

### 2. LoRa On-Air Packet Layout (ChaCha20-Poly1305 AEAD)
```text
Byte 0       : PROTOCOL_VERSION = 0x01
Byte 1       : PKT_TYPE         = 0x01 DATA_TEXT | 0x02 DATA_IMG | 0x03 ACK | 0x04 NACK
Bytes 2..13  : 12-byte CSPRNG Nonce (os.urandom(12) on CM5, Random.secure() on Android)
Bytes 14..N  : ChaCha20 ciphertext + 16-byte Poly1305 authentication tag
               Associated Data (AAD) = [PROTOCOL_VERSION, PKT_TYPE]
```

### 3. Decrypted Plaintext Layouts
- **`DATA_TEXT` / `DATA_IMG`:** `msg_id (2B BE)` | `chunk_idx (2B BE)` | `total_chunks (2B BE)` | `data (≤ 200 B)`
- **`ACK` / `NACK`:** `msg_id (2B BE)` | `chunk_idx (2B BE)` (4 B plaintext → **34 B** total LoRa packet)

### 4. Exact Byte Budget (SX1278 FIFO Limit = 255 Bytes)
| Component | Max Bytes |
| :--- | :---: |
| Header (`version` + `pkt_type`, bound as AAD) | `2 B` |
| CSPRNG Nonce | `12 B` |
| Chunk Metadata (`msg_id`, `chunk_idx`, `total_chunks`) | `6 B` |
| Chunk Data (UTF-8 text or WebP image slice) | `200 B` |
| Poly1305 AEAD Authentication Tag | `16 B` |
| **Total On-Air LoRa Payload** | **`236 B` ≤ `255 B` FIFO** |

### 5. Radio Config & Stop-and-Wait ARQ Parameters
- **LoRa PHY:** `433 MHz` (`433E6`), **SF7**, **BW 125 kHz**, **CR 4/5**, **SyncWord `0x12`**, **Hardware CRC ON**, **TX Power +17 dBm**
- **Time-on-Air Estimate:** ~`390 ms` for a full `250 B` frame at SF7 / 125 kHz
- **Stop-and-Wait ARQ:** `4.0 s` ACK timeout per chunk, up to `5` attempts (`MAX_RETRIES = 5`), duplicate-chunk deduplication (always re-ACKing retries in case the prior ACK was dropped on RF)
- **Adaptive WebP Image Compression:** Resizes photos to `≤ 160×160 px`, iteratively reduces quality (`60 → 45 → 35 → 25 → 15`) and dimensions if needed to target `≤ 6 KB` (~30 chunks max)
- **Key Pairing Verification:** Displays the non-secret first 8 uppercase hex chars of `SHA-256(psk)` (e.g., `F50E636C`) in both UIs so users can verify both devices hold the same 32-byte key without ever exposing it

---

## Repository Structure

```text
SPhone/
├── csem_bridge/
│   └── csem_bridge.ino              # ESP32-S3 N8R8 + SX1278 Arduino bridge firmware
├── lora_core.py                     # CM5 ChaCha20-Poly1305 AEAD, framing, chunker & WebP compressor
├── csem_app.py                      # CM5 interactive CLI chat client (/dev/ttyAMA0 @ 115200)
├── csem_transport.py                # CM5 thread-safe transport engine + SQLite history store
├── csem_gui.py                      # CM5 native dark GTK4 + Libadwaita Phosh messenger app
├── csem-messenger.svg               # App drawer vector icon for Phosh
├── csem-messenger.desktop           # Desktop entry launcher (~/.local/share/applications/)
├── csem_android/                    # Wire-compatible Flutter Android Companion MVP
│   ├── pubspec.yaml
│   ├── README.md
│   ├── lib/
│   │   ├── lora_core.dart           # Byte-for-byte Dart port of lora_core.py
│   │   ├── csem_transport.dart      # USB-OTG serial + ARQ + WebP compression
│   │   └── main.dart                # Dark Material 3 MVP UI + key pairing + retry
│   └── android/app/src/main/res/xml/
│       └── device_filter.xml        # USB-OTG filter (CP2102N, CH340/CH343, native ESP32-S3)
├── .github/workflows/
│   └── build-android-apk.yml        # Automated CI APK build & GitHub Release publisher
├── CSEM_Integration_and_Bringup_Report.pdf  # Detailed engineering bring-up & debug report (v2.0)
├── SPhone_Project_Knowledge.md      # Project vision, hardware roadmap & design notes
├── csec_core.py / csec_crypto.py    # Earlier AES-CBC + HMAC / time-window crypto experiments
└── client.py / server.py / sender.py / receiver.py / attack.py  # Early network/crypto prototypes
```

---

## Setup Guides

### 1. Flash the ESP32-S3 N8R8 LoRa Bridge (Windows / Arduino IDE)
1. **Install USB-to-UART Driver:** On Windows, install the official WHQL-signed **Silicon Labs CP210x Universal Windows Driver** (`Silicon Laboratories Inc. - Ports`) — available via Windows Update / Device Manager if the `CP2102N` shows Error Code 28.
2. **Install Board Core & Library:**
   - Board package: `esp32` by Espressif (`esp32:esp32 3.3.12`)
   - Library: **`LoRa`** by Sandeep Mistry (`0.8.0`)
3. **Select Exact Board Options (`Tools` menu):**
   - **Board:** `ESP32S3 Dev Module`
   - **Flash Size:** `8MB (64Mb)`
   - **PSRAM:** `OPI PSRAM`
   - **USB CDC On Boot:** `Disabled` (when using the `COM`/`UART` port) / `Enabled` (native `USB` port)
   - **Upload Speed:** `115200`
4. **Flash `csem_bridge/csem_bridge.ino`** *(if flashing stalls on `Connecting...`, hold `BOOT`, tap `RST`, release `BOOT`, and upload again)*.
5. **Verify on Serial Monitor (`115200` baud):**
   ```text
   [ESP32-S3 N8R8] Booting CSEM LoRa Bridge...
   [UART1] Ready @ 115200 baud (RX=GPIO18, TX=GPIO17)
   [ESP32-S3 N8R8] SX1278 initialized at 433 MHz!
   [ESP32-S3 N8R8] Config: SF7 | BW 125 kHz | CR 4/5 | SyncWord 0x12 | CRC ON
   ```

*(Equivalent CLI command: `arduino-cli compile --upload --port COM5 --fqbn esp32:esp32:esp32s3:PSRAM=opi,FlashSize=8M,UploadSpeed=115200,CDCOnBoot=default csem_bridge`)*

---

### 2. Configure the Raspberry Pi CM5 (`postmarketOS` / `Nura edge`)

> **CRITICAL CM5 Gotcha (`ttyAMA10` vs `ttyAMA0`):** On the CM5, `/dev/ttyAMA10` (`serial10`) is the **3-pin debug UART header** (owned by kernel console + `getty`). The **40-pin header Pins 8 & 10** belong to **RP1 UART0 (`/dev/ttyAMA0`)**, which is disabled by default.

1. **Enable RP1 UART0 in `/boot/usercfg.txt`** (upgrade-safe file included by `/boot/config.txt`):
   ```sh
   sudo cp /boot/usercfg.txt /boot/usercfg.txt.bak
   printf '\ndtparam=uart0=on\n' | sudo tee -a /boot/usercfg.txt
   ```
2. **Add udev permissions rule for `dialout`:**
   ```sh
   echo 'KERNEL=="ttyAMA0", MODE="0660", GROUP="dialout"' | sudo tee /etc/udev/rules.d/99-ttyama0.rules
   sudo udevadm control --reload-rules
   ```
3. **Install prebuilt Python packages** (via `apk` to avoid slow `musl` source builds):
   ```sh
   sudo apk add --no-cache py3-pyserial py3-cryptography py3-pillow py3-gobject3 libadwaita gtk4.0
   ```
4. **Reboot once & verify `/dev/ttyAMA0`:**
   ```sh
   sudo reboot
   # After reboot:
   ls -l /dev/ttyAMA0   # expect: crw-rw---- 1 root dialout ... /dev/ttyAMA0
   ```
5. **Deploy client files & generate your 32-byte key:**
   ```sh
   mkdir -p ~/csem_chat ~/.local/share/applications ~/.local/share/icons/hicolor/scalable/apps
   cp lora_core.py csem_app.py csem_transport.py csem_gui.py ~/csem_chat/
   cp csem-messenger.desktop ~/.local/share/applications/
   cp csem-messenger.svg ~/.local/share/icons/hicolor/scalable/apps/
   python3 ~/csem_chat/csem_app.py --gen-key   # writes ~/.csem_key (0600) & prints hex
   ```
6. **Launch:**
   - **Touchscreen GUI:** Tap **CSEM** in the Phosh app drawer (or run `python3 ~/csem_chat/csem_gui.py`).
   - **Terminal CLI:** Run `python3 ~/csem_chat/csem_app.py` (commands: plain text, `/img <path>`, `/ping`, `/status`, `/quit`).

---

### 3. Install & Pair the Android Companion (`v0.4.0`)
1. Download **`csem-android-mvp.apk`** from [GitHub Releases (`csem-mvp-v0.4.0`)](https://github.com/uLtRoNiX11/SPhone/releases/tag/csem-mvp-v0.4.0) and install over your previous build (auto-migrates your saved key into Contacts!).
2. Open **CSEM** → tap the **shield icon** → paste the 64-hex key from the CM5 (`cat ~/.csem_key`) → verify fingerprint **`F50E636C`**.
3. Pick any of the 3 built-in link modes:
   - **BLE (`CSEM-LoRa-BLE`) — Low-power pocket hop (~10–50m):** Turn on Bluetooth → tap **Scan & Connect BLE**. Uses Nordic UART Service (MTU up to `247 B`). Keeps your phone's Wi-Fi free!
   - **Wi-Fi Bridge (`CSEM-LoRa-Bridge`, pass `csem-lora-433`, `192.168.4.1:4330`):** Higher speed (~30–100m), ideal for WebP images.
   - **USB-OTG:** Wired fallback for a direct ESP32-S3 connection (`device_filter.xml` auto-matches `CP2102N`, `CH34x`, and native ESP32-S3 USB).

> **Range Architecture (Kilometers):** BLE and Wi-Fi only link your phone to your nearby pocket ESP32-S3 bridge. **Kilometer-scale distance (1–5+ km at SF7, 5–15 km at SF10–SF12)** is carried by the **433 MHz SX1278 LoRa radio** between two ESP32-S3 + Ra-02 nodes!

*(To build locally instead of GitHub Actions, see [`csem_android/README.md`](./csem_android/README.md).)*

---

## Key Lessons Learned During Bring-Up
Full logs and screenshots are documented in [`CSEM_Integration_and_Bringup_Report.pdf`](./CSEM_Integration_and_Bringup_Report.pdf):
1. **CP2102N Missing Driver (`Code 28`):** `silabs.com` blocked automated download requests (`HTTP 403`), so the official WHQL-signed driver (`11.2.0.167`) was installed directly via Windows Update.
2. **CM5 `ttyAMA10` vs `ttyAMA0`:** Device tree inspection saved hours — `/dev/ttyAMA10` is the debug console/`getty`, whereas 40-pin header Pins 8 & 10 require `dtparam=uart0=on` (`/dev/ttyAMA0`).
3. **AGP 8 Namespace Compatibility in CI:** Older Flutter plugins such as `usb_serial` omit `namespace` in `build.gradle`. The GitHub Actions workflow patches pub-cache plugin manifests/build files directly before `assembleRelease` without modifying root Gradle `afterEvaluate` hooks.
4. **Why `Failed (No ACK)` Appears With One Radio:** Stop-and-Wait ARQ expects an encrypted `PKT_ACK (0x03)` from a listening peer. Until the second ESP32-S3 + Ra-02 bridge is attached to Android, packets transmit cleanly over RF and time out waiting for a reply.

---

## Security Notes
- **Never commit `~/.csem_key` or SSH credentials.** This repository is public; only the non-secret SHA-256 fingerprint prefix is referenced in documentation.
- **Active vs. Legacy Crypto:** The live CSEM radio stack uses **`lora_core.py` / `lora_core.dart` (`ChaCha20-Poly1305` AEAD)**. The earlier `csec_core.py` and `csec_crypto.py` files remain in the repository for historical reference from the initial AES-CBC + HMAC prototype.
- **Android Permissions:** The Android companion uses `INTERNET` strictly for the local off-grid ESP32-S3 SoftAP TCP socket (`192.168.4.1:4330`) — zero cloud servers, zero external traffic. All payloads remain ChaCha20-Poly1305 encrypted even across the local Wi-Fi hop.

---

## Roadmap
- [x] Verify ESP32-S3 N8R8 + SX1278 433 MHz bridge firmware (`COM5`)
- [x] Enable CM5 RP1 UART0 (`/dev/ttyAMA0`) and verify live encrypted LoRa TX
- [x] Ship native dark GTK4 + Libadwaita touchscreen app on CM5 Phosh
- [x] Ship wire-compatible Flutter Android MVP v0.2.0 (Wi-Fi Bridge + USB-OTG) via GitHub Actions (`csem-mvp-v0.2.0`)
- [x] Verify live two-way encrypted CM5 ↔ ESP32-S3 N8R8 ↔ Android messaging with `✓ ACK`
- [ ] Pair second ESP32-S3 + Ra-02 bridge for two-way over-the-air 433 MHz RF range tests (RSSI/SNR logging)
- [ ] Upgrade CM5 power rail to a dedicated 5V/5A PSU to eliminate `hwmon hwmon3` undervoltage events
- [ ] Add Android local SQLite message persistence & key QR-code pairing
- [ ] Design custom KiCad CM5 carrier PCB integrating ESP32-S3, SX1278, battery charger & power rails
- [ ] Add multi-hop LoRa mesh forwarding + automatic SIM7600G-H LTE fallback when cellular is available
