<p align="center">
  <img src="./csem_icon_1024.png" alt="csem. app icon" width="148" style="border-radius: 30px;" />
</p>

<h1 align="center">csem. — SPhone Off-Grid Encrypted LoRa Messenger</h1>

<p align="center">
  <em>"Culture should not exist only for those who can afford it."</em>
</p>

<p align="center">
  An open, intentional, zero-server encrypted communication platform built around a
  <strong>Raspberry Pi CM5 handheld</strong> (postmarketOS / Nura edge / Phosh), an
  <strong>ESP32-S3 N8R8 4-way radio bridge</strong>, a
  <strong>Semtech SX1278 (Ra-02) 433 MHz LoRa transceiver</strong>, and a
  <strong>Flutter Android companion app</strong> — with a minimalist pure-black <code>Geist Mono</code> UI,
  end-to-end authenticated encryption, adaptive WebP image transfers, multi-device contacts,
  and tri-mode <strong>BLE + Wi-Fi AP + USB-OTG</strong> bridging.
</p>

<p align="center">
  <a href="https://github.com/uLtRoNiX11/SPhone/actions/workflows/build-android-apk.yml">
    <img src="https://github.com/uLtRoNiX11/SPhone/actions/workflows/build-android-apk.yml/badge.svg" alt="Build CSEM Android APK" />
  </a>
  <img src="https://img.shields.io/badge/Version-v0.4.0-000000" alt="Version v0.4.0" />
  <img src="https://img.shields.io/badge/LoRa-433%20MHz%20SF7%20BW125-111111" alt="LoRa 433 MHz" />
  <img src="https://img.shields.io/badge/Crypto-ChaCha20--Poly1305%20%2B%20CSEC-111111" alt="Crypto" />
  <img src="https://img.shields.io/badge/CM5%20UI-GTK4%20%2B%20Libadwaita-111111" alt="CM5 GTK4 UI" />
  <img src="https://img.shields.io/badge/Android-Flutter%20BLE%2FWi--Fi%2FUSB-111111" alt="Android Flutter" />
</p>

<p align="center">
  <a href="https://github.com/uLtRoNiX11/SPhone/releases/download/csem-mvp-v0.4.0/csem-android-mvp.apk"><strong>Download Android APK (v0.4.0 · 22.2 MB)</strong></a>
  &nbsp;·&nbsp;
  <a href="./CSEM_Integration_and_Bringup_Report.pdf"><strong>Full Technical Report PDF (v6.0)</strong></a>
  &nbsp;·&nbsp;
  <a href="https://github.com/uLtRoNiX11/SPhone/releases"><strong>All Releases</strong></a>
</p>

---

## Table of Contents

1. [Why SPhone & `csem.` Exist](#1-why-sphone--csem-exist)
2. [Live System Status & Release History](#2-live-system-status--release-history)
3. [How the Complete System Works (Architecture & Range Physics)](#3-how-the-complete-system-works-architecture--range-physics)
4. [Inside Your Custom CSEC Protocol & Active AEAD Stack](#4-inside-your-custom-csec-protocol--active-aead-stack)
5. [End-to-End Packet Lifecycle (Step-by-Step)](#5-end-to-end-packet-lifecycle-step-by-step)
6. [How the `csem.` Apps Work (CM5 Linux + Android)](#6-how-the-csem-apps-work-cm5-linux--android)
7. [ESP32-S3 N8R8 4-Way Bridge Firmware](#7-esp32-s3-n8r8-4-way-bridge-firmware)
8. [Hardware Stack, Verified Pinout & Power Safety](#8-hardware-stack-verified-pinout--power-safety)
9. [Complete Setup Guides (ESP32-S3, CM5, Android)](#9-complete-setup-guides-esp32-s3-cm5-android)
10. [Engineering Problems Encountered & Exact Fixes](#10-engineering-problems-encountered--exact-fixes)
11. [Repository File Map](#11-repository-file-map)
12. [Security & Public-Repository Hygiene](#12-security--public-repository-hygiene)
13. [Roadmap](#13-roadmap)

---

## 1. Why SPhone & `csem.` Exist

Modern messaging platforms trade privacy and attention for monetization — requiring cell towers, cloud servers, constant internet, telemetry, and algorithmic engagement. **SPhone** and its messenger **`csem.`** are built as a physical, open alternative for:

- **Rural & disconnected regions** without reliable cellular coverage
- **Disaster response & emergency fallback** when cell towers fail
- **Privacy-conscious users** who want verifiable, local cryptography with zero cloud dependency
- **Intentional handheld computing** — calm monochrome `Geist Mono` design, zero feeds, zero notifications noise, pure utility

Every layer of the stack — from the LoRa SPI pin remapping and UART frame parser, to the ChaCha20-Poly1305 AEAD packet format, Stop-and-Wait ARQ retries, WebP compressor, SQLite contact store, Linux GTK4 app, and Android Flutter app — is owned, auditable, and designed to survive messy real-world hardware.

---

## 2. Live System Status & Release History

### Current Verified Status

| Subsystem | Status | Verified Details |
| :--- | :--- | :--- |
| **ESP32-S3 N8R8 4-Way Bridge** | **LIVE & Verified** | Flashed & hash-verified on `COM5` (`default_8MB`, `1.14 MB / 3.3 MB` flash, `51 KB` RAM). Runs `UART1` + `Wi-Fi SoftAP` + `BLE NUS` + `SX1278 433 MHz` simultaneously. |
| **CM5 RP1 UART0 Link** | **LIVE & Verified** | Enabled via `dtparam=uart0=on` in `/boot/usercfg.txt` (`/dev/ttyAMA0`, `crw-rw---- root:dialout`, IRQ `125`). Verified live encrypted `[LoRa TX]` frames. |
| **CM5 Linux App (`csem_gui.py`)** | **LIVE on Phosh** | Pure black `#000000`/`#FFFFFF` + `Geist Mono`, `csem.` icon, multi-device SQLite Contacts, Pillow→PNG WebP previews + full-screen Lightbox Viewer (`zoom 2x` + `save`). |
| **CM5 CLI Client (`csem_app.py`)** | **LIVE & Verified** | Headless terminal client over `/dev/ttyAMA0 @ 115200` with `/img`, `/ping`, `/status`, `/quit`. |
| **Android Companion (`v0.4.0`)** | **APK Published** | Pure black + bundled `Geist Mono`, `csem.` launcher mipmaps, multi-device Contacts, pinch-to-zoom Viewer (`1x–5x`), **BLE + Wi-Fi + USB-OTG** (`22.2 MB`). |
| **Live 2-Way Encrypted Chat** | **LIVE & Verified** | Confirmed end-to-end **ChaCha20-Poly1305** text, WebP image (`4,946 B` `rx_...webp` received!), and **`✓ ACK`** between CM5 and Android. |
| **SIM7600G-H 4G/5G HAT & Debug UART** | **Preserved** | `/dev/ttyUSB1` (GNSS), `/dev/ttyUSB2–3` (modem/AT control), and `/dev/ttyAMA10` (3-pin debug console) completely untouched. |

### Release History (Automated GitHub Actions CI)

| Tag | Build Run | Key Milestone |
| :--- | :--- | :--- |
| [`csem-mvp-v0.1.0`](https://github.com/uLtRoNiX11/SPhone/releases/tag/csem-mvp-v0.1.0) | `#51642744525` (`5m57s`) | First automated Flutter Android APK (`21.5 MB`), USB-OTG serial, ChaCha20-Poly1305, WebP, ARQ |
| [`csem-mvp-v0.2.0`](https://github.com/uLtRoNiX11/SPhone/releases/tag/csem-mvp-v0.2.0) | `#51644926159` | Added off-grid **Wi-Fi Bridge mode** (`CSEM-LoRa-Bridge` / `192.168.4.1:4330`, `21.7 MB`) — first live 2-way CM5 ↔ Android chat! |
| [`csem-mvp-v0.3.0`](https://github.com/uLtRoNiX11/SPhone/releases/tag/csem-mvp-v0.3.0) | `#51651138373` (`4m20s`) | Added **BLE Nordic UART Service (`CSEM-LoRa-BLE`)** (`21.9 MB`) + ESP32-S3 4-way bridge (`default_8MB`) |
| [`csem-mvp-v0.4.0`](https://github.com/uLtRoNiX11/SPhone/releases/tag/csem-mvp-v0.4.0) | `#51653702684` (`5m26s`) | Pure black monochrome theme, bundled **`Geist Mono`**, **`csem.`** icon, multi-device **Contacts**, full-screen **Image Viewer** (`22.2 MB`) |

---

## 3. How the Complete System Works (Architecture & Range Physics)

```mermaid
flowchart LR
    subgraph CM5["Person B: Raspberry Pi CM5 (sphone)"]
        CGUI["csem_gui.py\nGTK4 + Libadwaita\nGeist Mono · #000/#FFF"]
        CTRAN["csem_transport.py\nMulti-Key RX + ARQ\n+ Pillow->PNG Lightbox"]
        CDB[("history.db (SQLite)\ncontacts + messages")]
        CCORE["lora_core.py\nChaCha20-Poly1305\nWebP + 200B Chunker"]
        CUART["/dev/ttyAMA0\nRP1 UART0 · Pins 8 & 10"]
        CGUI <--> CTRAN
        CTRAN <--> CDB
        CTRAN <--> CCORE
        CCORE <--> CUART
    end

    subgraph BR1["ESP32-S3 N8R8 4-Way Bridge #1"]
        ESP1["csem_bridge.ino\nZero-Echo Frame Relay\n[0xAA, 0x55, len, ...]"]
        WIFI1["Wi-Fi SoftAP\nCSEM-LoRa-Bridge\n192.168.4.1:4330"]
        BLE1["BLE NUS\nCSEM-LoRa-BLE\nMTU up to 247B"]
        SX1["SX1278 Ra-02\n433 MHz · SF7 · BW125\nCR 4/5 · Sync 0x12 · CRC"]
        ESP1 <--> WIFI1
        ESP1 <--> BLE1
        ESP1 <-->|"SPI (10,11,12,13)\nRST=4 · DIO0=2"| SX1
    end

    subgraph AND["Person A: Android Smartphone (csem. v0.4.0)"]
        AAPP["Flutter App\nGeist Mono · #000/#FFF\nContacts + Lightbox"]
        ATRAN["csem_transport.dart\nWi-Fi / BLE / USB-OTG\nMulti-Key RX + ARQ"]
        ACORE["lora_core.dart\nChaCha20-Poly1305\nWebP + 200B Chunker"]
        AAPP <--> ATRAN
        ATRAN <--> ACORE
    end

    subgraph REMOTE["Remote Peer (Kilometers Away)"]
        SX2["SX1278 Ra-02 #2\n433 MHz"]
        ESP2["ESP32-S3 N8R8 #2"]
        HOST2["2nd CM5 or Phone"]
        SX2 <--> ESP2 <--> HOST2
    end

    CUART <-->|"115200 8N1"| ESP1
    WIFI1 <-.->|"~30–100m Local Hop"| ATRAN
    BLE1 <-.->|"~10–50m Pocket Hop"| ATRAN
    SX1 <==>|"433 MHz LoRa RF\n1–5+ km (SF7) / 5–15 km (SF10–12)"| SX2
```

### Understanding Range Physics (Critical!)
- **BLE (~10–50 m)** and **Wi-Fi SoftAP (~30–100 m)** are **only the local wireless hop** connecting your Android phone to your nearby pocket ESP32-S3 radio (no router, no internet, no OTG cable required!).
  - **BLE (`CSEM-LoRa-BLE`)** uses minimal battery and keeps your phone's normal Wi-Fi free.
  - **Wi-Fi Bridge (`CSEM-LoRa-Bridge`)** has higher throughput and lower latency, ideal for rapid WebP image transfers.
  - **USB-OTG** offers a direct wired fallback when preferred.
- **433 MHz LoRa (`SX1278 Ra-02`)** is what travels **kilometers** off-grid between two separate ESP32-S3 + Ra-02 nodes — one carried by each person.
- **Because Bridge #1 relays identically across all 4 interfaces**, right now with **one** ESP32-S3 + Ra-02 you already get live encrypted 2-way **CM5 ↔ Android** messaging & WebP images *while* simultaneously broadcasting every packet out over 433 MHz LoRa!

---

## 4. Inside Your Custom CSEC Protocol & Active AEAD Stack

This repository contains **both** stages of the custom **CSEC** cryptography design:

### A. Original CSEC Time-Window Key Rotation Concept (`csec_core.py` & `csec_crypto.py`)
The original **CSEC** research prototype established three strong cryptographic principles:
1. **Base Secret Derivation:** Converts a shared keyword/passphrase into a 256-bit base secret via `SHA-256`.
2. **Synchronized Time-Window Session Keys:** Divides Unix time into fixed windows (`window = floor(time.time() / interval)`, e.g. 600 s = 10 min) and computes a rotating session key:
   ```text
   session_key = HMAC-SHA256(base_secret, str(window))
   ```
   This limits the blast radius if any single session key were ever compromised — keys rotate automatically without any server handshake or round-trip over low-bandwidth LoRa!
3. **Strict Key Separation (Encrypt-then-MAC):** Never reuses the same key for encryption and authentication:
   ```text
   enc_key = HMAC-SHA256(session_key, b"encryption")      # AES-256-CBC confidentiality
   mac_key = HMAC-SHA256(session_key, b"authentication")  # HMAC-SHA256(iv || ciphertext) integrity
   ```
   *(Early prototype `attack.py`, `client.py`, `server.py`, `sender.py`, and `receiver.py` tested message exchange and tampering detection against this design.)*

### B. Active Production `csem.` Wire Protocol (`lora_core.py` & `lora_core.dart`)
For real **433 MHz LoRa** (where the SX1278 hardware FIFO hard-caps packets at **255 bytes**!), the live `csem.` messenger upgrades CSEC's transport cryptography to **RFC 8439 `ChaCha20-Poly1305` AEAD** — saving 32+ bytes of padding/HMAC overhead per packet, running blazingly fast in software on ARM64 Linux and mobile CPUs without hardware AES, and providing built-in authenticated encryption with associated data (AAD):

| Property | Original Prototype (`csec_crypto.py`) | Active LoRa Stack (`lora_core.py` / `.dart`) |
| :--- | :--- | :--- |
| **Cipher** | AES-256-CBC (needs PKCS#7 padding) | **ChaCha20** stream cipher (zero padding bloat!) |
| **Authentication** | Separate HMAC-SHA256 (32 B tag) | **Poly1305** AEAD MAC (16 B tag — half the air time!) |
| **Nonce / IV** | 16 B random CBC IV | **12 B CSPRNG nonce** (`os.urandom(12)` / `Random.secure()`) |
| **Header Integrity** | Unbound | **AAD = `[PROTOCOL_VERSION, PKT_TYPE]`** (prevents downgrade/type-flipping!) |
| **Key Model** | Keyword → SHA-256 → time-window HMAC | **Per-contact 256-bit random PSK** (64 hex chars, multi-contact SQLite/SharedPrefs) |
| **Key Verification** | Manual | Non-secret **8-char SHA-256 fingerprint** (e.g. `F50E636C`) |

> **Future CSEC v2 Layer (Clean Upgrade Path):** Because `lora_core.py` / `lora_core.dart` already pass a 32-byte key into `CSEMCodec`, you can layer CSEC's exact time-window rotation directly on top (`session_key = HMAC-SHA256(contact_psk, str(floor(now / 600)))`) — checking `window`, `window - 1`, and `window + 1` to tolerate clock skew between offline devices!

### C. Exact Wire Frame & On-Air Byte Budget

**1. Outer Transport Frame (identical over UART0, Wi-Fi TCP, BLE NUS, and USB-OTG):**
```text
+----------+----------+---------------+-----------------------------+
|  0xAA    |  0x55    |  len (1 byte) |  raw LoRa payload (len B)   |
+----------+----------+---------------+-----------------------------+
   Sync 1     Sync 2       1 .. 255          34 .. 236 bytes
```

**2. Inner Encrypted LoRa Payload (`len` bytes):**
```text
+-------------+--------------+-------------------+--------------------------------+------------------+
|  ver (1 B)  |  type (1 B)  |  nonce (12 B)     |  ChaCha20 ciphertext           |  Poly1305 (16 B) |
|    0x01     |  0x01..0x04  |  CSPRNG random    |  (plaintext length bytes)      |  AEAD MAC tag    |
+-------------+--------------+-------------------+--------------------------------+------------------+
 \___________  _____________/                     \_______________________________  _________________/
             \/                                                                   \/
       Bound as AAD                                               Encrypted & Authenticated
```

**3. Packet Types & Decrypted Plaintext Layouts:**
- **`0x01 DATA_TEXT`:** `msg_id (2B uint16 BE)` | `chunk_idx (2B uint16 BE)` | `total_chunks (2B uint16 BE)` | `utf8_bytes (≤ 200 B)`
- **`0x02 DATA_IMG`:** `msg_id (2B uint16 BE)` | `chunk_idx (2B uint16 BE)` | `total_chunks (2B uint16 BE)` | `webp_bytes (≤ 200 B)`
- **`0x03 ACK`:** `msg_id (2B uint16 BE)` | `chunk_idx (2B uint16 BE)` → **34 B total on air!**
- **`0x04 NACK`:** `msg_id (2B uint16 BE)` | `chunk_idx (2B uint16 BE)` → **34 B total on air!**

**4. Maximum Byte Budget vs SX1278 Hardware FIFO (`255 B`):**
`2 B (AAD header)` + `12 B (nonce)` + `6 B (chunk metadata)` + `200 B (data chunk)` + `16 B (Poly1305 tag)` = **`236 B`** ≤ `255 B` FIFO limit (`19 B` headroom!).

### D. Radio PHY & Timing Parameters
- **Frequency:** `433 MHz` (`433E6`)
- **Spreading Factor:** `SF7` (symbol time $T_{sym} = 2^7 / 125000 = 1.024\text{ ms}$)
- **Bandwidth:** `125 kHz` (`125E3`)
- **Coding Rate:** `4/5` (`CR = 5`)
- **Sync Word:** `0x12` (private network isolation)
- **Hardware CRC:** Enabled (`LoRa.enableCrc()`)
- **TX Power:** `+17 dBm` (`PA_BOOST`)
- **Estimated Time-on-Air (250 B frame):** `~390 ms`
- **Stop-and-Wait ACK Timeout:** `4.0 s` (CM5) / `4.5 s` (Android, extra margin for BLE chunking)
- **Max Attempts per Chunk:** `5` (`MAX_RETRIES = 5`)

---

## 5. End-to-End Packet Lifecycle (Step-by-Step)

When you tap **Send** on Android (sending `"hello"` or a photo to the CM5):

1. **Optional WebP Compression (for images):**
   - CM5 (`Pillow`): resizes thumbnail to `≤ 160×160 px`, tries qualities `60 → 45 → 35 → 25 → 15` (`method=6`), and shrinks dimensions by 25% up to 3 rounds if still `> 6,000 B`.
   - Android (`flutter_image_compress`): compresses to WebP (`minWidth/Height 160`), stepping qualities `55 → 40 → 28 → 18` until `≤ 6,000 B`.
   - A 4–6 KB photo splits into only **20–30 chunks** (`200 B` each).
2. **Chunking & Encryption:**
   - Allocates a random-seeded 16-bit `msg_id`.
   - For each chunk `idx` of `total`: builds plaintext header, draws a **brand-new 12-byte CSPRNG nonce**, encrypts with the active contact's 32-byte key + AAD `[0x01, pkt_type]`, wraps in `[0xAA, 0x55, len, payload]`.
3. **Send via Active Link Mode (Stop-and-Wait):**
   - Android sends the framed bytes via **BLE NUS** (chunked to negotiated `MTU - 3`, up to `244 B`, `12 ms` spacing), **Wi-Fi TCP** (`192.168.4.1:4330`, `tcpNoDelay = true`), or **USB-OTG** (`115200 8N1`).
4. **ESP32-S3 4-Way Zero-Echo Relay:**
   - State-machine parser (`WAIT_SYNC_1 → WAIT_SYNC_2 → WAIT_LEN → READ_PAYLOAD`, `1.0 s` stall recovery) extracts the complete frame.
   - Immediately relays it to **every other** interface (`UART1` to CM5 + `Wi-Fi` clients + `LoRa TX` at 433 MHz) — **never echoing back to the sender interface**.
5. **CM5 Multi-Contact Decryption & Deduplication:**
   - Reads the framed bytes from `/dev/ttyAMA0`, tries the active contact's `CSEMCodec` first, then checks all other saved contacts' keys (takes `< 0.1 ms`).
   - If Poly1305 verification fails (wrong key, RF corruption, tampered header), increments `bad_tag` and drops silently.
   - On valid chunk: **immediately sends back an encrypted `ACK(msg_id, chunk_idx)`** (even if this chunk is a duplicate whose previous ACK was lost!).
6. **Reassembly, Storage & Rendering:**
   - Once all `total_chunks` arrive for `(contact_id, msg_id)`, joins them in order:
     - **Text:** saved to SQLite `messages` table (`history.db`), rendered immediately as a monochrome bubble.
     - **Image:** written to `~/.local/share/csem/images/rx_<ts>_<id>.webp`, decoded safely via **`Pillow → PNG → Gdk.Texture`** (bypassing flaky GTK4/glycin WebP loaders), rendered as a clickable bubble thumbnail opening the full-screen Lightbox Viewer!
7. **ACK Confirmation:**
   - The encrypted `ACK` travels back through `UART0 → ESP32-S3 → BLE/Wi-Fi (+ LoRa TX) → Android`, turning the sender's bubble status from `sending…` to **`✓ ack`**.

---

## 6. How the `csem.` Apps Work (CM5 Linux + Android)

Both apps share a **unified minimalist pure-black monochrome design language**:
- **Palette:** `#000000` canvas · `#0A0A0A` cards/sheets · `#111111` incoming bubbles · `#262626` 1px borders · `#FFFFFF` outgoing bubbles & primary buttons (`#000000` text)
- **Typography:** **`Geist Mono`** (`Regular 400`, `Medium 500`, `Bold 700`) — installed locally on CM5 (`~/.local/share/fonts/`) and bundled inside the Android APK (`assets/fonts/`)
- **Brand Mark:** Minimalist pure black icon with centered white **`csem.`** in `Geist Mono Bold` (`csem_icon_1024.png` + `csem-messenger.svg`)

### Feature Parity Matrix

| Feature | CM5 Linux (`csem_gui.py`) | Android (`csem_android/` v0.4.0) |
| :--- | :---: | :---: |
| Pure Black Monochrome + `Geist Mono` | ✅ | ✅ |
| Minimalist `csem.` App Icon | ✅ (SVG + 512 PNG) | ✅ (All mipmaps `mdpi`–`xxxhdpi`) |
| Multi-Device Contacts List | ✅ (SQLite `contacts`) | ✅ (`SharedPreferences` JSON) |
| Per-Contact ChaCha20-Poly1305 Keys | ✅ + auto-migrates `~/.csem_key` | ✅ + auto-migrates v0.1–v0.3 key |
| Built-in Key Generator + Copy Key | ✅ | ✅ |
| Multi-Key Incoming Decryption | ✅ | ✅ |
| Adaptive WebP Image Sending | ✅ (Pillow) | ✅ (`flutter_image_compress`) |
| Full-Screen Image Lightbox Viewer | ✅ (`zoom 2x` + `save` to `~/Pictures`) | ✅ (pinch-to-zoom `1x–5x`) |
| Delivery Status & Tap-to-Retry | ✅ | ✅ |
| Link & Security Diagnostics Sheet | ✅ (`tx/rx/ack/retry/bad`) | ✅ (`tx/rx/ack/retry/bad`) |
| Transport Modes | `/dev/ttyAMA0` UART0 | **BLE** · **Wi-Fi** · **USB-OTG** |
| Offline Message Persistence | ✅ SQLite (`history.db`) | In-memory (SQLite on roadmap) |

---

## 7. ESP32-S3 N8R8 4-Way Bridge Firmware

[`csem_bridge/csem_bridge.ino`](./csem_bridge/csem_bridge.ino) turns a single **ESP32-S3-DevKitC-1 Rev1 (N8R8)** into a concurrent 4-interface packet router:

| Interface | Config / Identifiers | Notes |
| :--- | :--- | :--- |
| **`UART1` (CM5)** | `RX1 = GPIO 18`, `TX1 = GPIO 17`, `115200 8N1`, `1 KB` RX buffer | Debug text NEVER printed on `Serial1` |
| **`Wi-Fi SoftAP`** | SSID `CSEM-LoRa-Bridge` · Pass `csem-lora-433` · IP `192.168.4.1` · TCP `4330` | Up to 2 concurrent TCP clients, `setNoDelay(true)` for fast ACKs |
| **`BLE NUS`** | Name `CSEM-LoRa-BLE` · Service `6E400001-B5A3-F393-E0A9-E50E24DCCA9E` | Lock-free `1024 B` RX ring buffer (callback → `loop()`), dynamic `getPeerMTU()`, chunked notify, auto re-advertising on disconnect |
| **`SX1278 LoRa`** | `433 MHz`, `SF7`, `BW 125 kHz`, `CR 4/5`, `SyncWord 0x12`, `CRC ON`, `+17 dBm` | Blocking TX with immediate `LoRa.receive()` return; prints RSSI/SNR to USB `Serial` (`COM5`) |

**Flash Memory Footprint (`default_8MB` partition scheme):**
- Program storage: `1,136,575 B` (**34%** of `3,342,336 B` app partition — plenty of headroom!)
- Dynamic RAM: `51,080 B` (**15%** of `327,680 B`)

---

## 8. Hardware Stack, Verified Pinout & Power Safety

### Components
- **Host Handheld:** Raspberry Pi CM5 on CM5 IO Board + Waveshare 7" DSI Display + Waveshare M.2 SIM7600G-H 4G/5G HAT (`USB1` GNSS, `USB2–3` modem/AT control — untouched)
- **Radio Bridge MCU:** ESP32-S3-DevKitC-1 Rev1 — **N8R8** (`QFN56 rev v0.2`, 8 MB Flash, 8 MB embedded **Octal PSRAM**, crystal 40 MHz)
- **LoRa Transceiver:** Semtech **SX1278 (Ra-02)** 433 MHz module + 433 MHz antenna

### Verified N8R8 Safe Pinout (Avoids Internal Octal PSRAM GPIOs 35–37)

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

### Critical Safety Rules
1. **433 MHz antenna attached BEFORE power-on / TX** — transmitting unloaded can damage the SX1278 PA.
2. **Strictly 3.3V on Ra-02** — never touch header Pin 2 or Pin 4 (5V).
3. **Never dual-power 3.3V** — unplug wire `W-03` (CM5 `3.3V`) whenever ESP32-S3 USB is connected.
4. **CM5 Undervoltage Advisory (`hwmon hwmon3`):** With the 7" DSI display + SIM7600G-H HAT attached, the CM5 logs undervoltage warnings at boot (`17s`, `25s`, `35s`). Use a dedicated regulated **5V/5A USB-C PSU** for portable/standalone use.

---

## 9. Complete Setup Guides

### A. Flash ESP32-S3 N8R8 (Windows / Arduino IDE or CLI)
1. **Driver:** If `CP2102N` shows Error Code 28 in Device Manager, install **`Silicon Laboratories Inc. - Ports`** via Windows Update (verified version: `11.2.0.167`, no reboot needed).
2. **Dependencies:** Core `esp32:esp32` (`3.3.12`) + Library **`LoRa`** by Sandeep Mistry (`0.8.0`).
3. **Board Options (`Tools` menu):**
   - **Board:** `ESP32S3 Dev Module`
   - **Flash Size:** `8MB (64Mb)`
   - **Partition Scheme:** `8M with spiffs (3MB APP/1.5MB SPIFFS)` *(required for Wi-Fi + BLE + LoRa!)*
   - **PSRAM:** `OPI PSRAM`
   - **USB CDC On Boot:** `Disabled` (`COM`/`UART` port) · `Enabled` (native `USB` port)
   - **Upload Speed:** `115200`
4. **CLI Flash:**
   ```powershell
   arduino-cli compile --clean --upload --port COM5 `
     --fqbn "esp32:esp32:esp32s3:PSRAM=opi,FlashSize=8M,PartitionScheme=default_8MB,UploadSpeed=115200,CDCOnBoot=default" `
     csem_bridge
   ```
5. **Expected Serial Monitor Output (`115200` baud):**
   ```text
   [ESP32-S3 N8R8] Booting CSEM 4-Way Bridge (UART1 + WiFi AP + BLE NUS + LoRa)...
   [UART1] Ready @ 115200 baud (RX=GPIO18, TX=GPIO17)
   [WiFi AP] Ready | SSID: CSEM-LoRa-Bridge | IP: 192.168.4.1 | TCP Port: 4330
   [BLE] Ready | Name: CSEM-LoRa-BLE | Service: 6E400001-B5A3-F393-E0A9-E50E24DCCA9E
   [ESP32-S3 N8R8] SX1278 initialized at 433 MHz!
   [ESP32-S3 N8R8] Config: SF7 | BW 125 kHz | CR 4/5 | SyncWord 0x12 | CRC ON
   ```

### B. Configure Raspberry Pi CM5 (`postmarketOS` / `Nura edge`)
1. **Enable RP1 UART0 on 40-pin header Pins 8 & 10** (NOT `/dev/ttyAMA10`, which is the 3-pin debug console!):
   ```sh
   sudo cp /boot/usercfg.txt /boot/usercfg.txt.bak
   printf '\ndtparam=uart0=on\n' | sudo tee -a /boot/usercfg.txt
   echo 'KERNEL=="ttyAMA0", MODE="0660", GROUP="dialout"' | sudo tee /etc/udev/rules.d/99-ttyama0.rules
   sudo udevadm control --reload-rules
   sudo reboot
   ```
   After reboot, confirm: `ls -l /dev/ttyAMA0` → `crw-rw---- 1 root dialout ... /dev/ttyAMA0`.
2. **Install prebuilt packages via `apk` (fast `musl` binaries):**
   ```sh
   sudo apk add --no-cache py3-pyserial py3-cryptography py3-pillow py3-gobject3 libadwaita gtk4.0
   ```
3. **Install app, fonts & minimalist `csem.` icon:**
   ```sh
   mkdir -p ~/csem_chat ~/.local/share/fonts ~/.local/share/applications \
            ~/.local/share/icons/hicolor/512x512/apps ~/.local/share/icons/hicolor/scalable/apps
   cp lora_core.py csem_app.py csem_transport.py csem_gui.py ~/csem_chat/
   cp csem_android/assets/fonts/GeistMono-*.ttf ~/.local/share/fonts/
   cp csem-messenger.svg ~/.local/share/icons/hicolor/scalable/apps/csem-messenger.svg
   cp csem_icon_1024.png ~/.local/share/icons/hicolor/512x512/apps/csem-messenger.png
   cp csem-messenger.desktop ~/.local/share/applications/csem-messenger.desktop
   fc-cache -f ~/.local/share/fonts
   ```
4. **Launch:** Tap **`csem.`** in the Phosh app drawer (or run `python3 ~/csem_chat/csem_gui.py`). For headless CLI: `python3 ~/csem_chat/csem_app.py` (`/img <path>`, `/ping`, `/status`, `/quit`).

### C. Install & Pair Android Companion (`v0.4.0`)
1. Download & sideload **`csem-android-mvp.apk`** (`22.2 MB`): [Direct Download (`csem-mvp-v0.4.0`)](https://github.com/uLtRoNiX11/SPhone/releases/download/csem-mvp-v0.4.0/csem-android-mvp.apk).
2. Open **`csem.`** → tap **contacts (top-left)** → **`+ add`** (or use the shield sheet if migrating). Paste the 64-hex key from the CM5 (`cat ~/.csem_key` or tap `copy contact key hex` on CM5). Confirm both devices show the **exact same 8-char fingerprint** (e.g., `F50E636C`).
3. Tap the **shield icon** and choose your link mode:
   - **`ble` (Recommended pocket mode):** Turn on Bluetooth → **`scan & connect ble`** (`CSEM-LoRa-BLE`).
   - **`wi-fi` (Fastest for images):** Join Wi-Fi `CSEM-LoRa-Bridge` (pass `csem-lora-433`) → **`connect wi-fi bridge`** (`192.168.4.1:4330`).
   - **`usb` (Wired fallback):** Plug in an ESP32-S3 via USB-OTG → **`connect usb-otg`**.

---

## 10. Engineering Problems Encountered & Exact Fixes

Every single issue below was encountered and resolved on real hardware/CI during this build (full logs in [`CSEM_Integration_and_Bringup_Report.pdf`](./CSEM_Integration_and_Bringup_Report.pdf)):

| # | Problem | Root Cause | Exact Fix |
| :---: | :--- | :--- | :--- |
| 1 | ESP32-S3 invisible to Arduino IDE | `CP2102N` Error Code 28; `silabs.com` returned HTTP `403` | Installed WHQL-signed `Silicon Laboratories Inc. - Ports - 11.2.0.167` via Windows Update → `COM5` online, no reboot |
| 2 | Stale deauther `.bin` / PSRAM conflict | Default ESP32-S3 config assumes 4 MB flash & conflicts with GPIOs 35–37 | Flashed remapped `csem_bridge.ino` with `FlashSize=8M, PSRAM=opi` |
| 3 | CM5 `/dev/ttyAMA10` locked `root:root` | `serial10` is the **3-pin debug UART** occupied by kernel console + `getty`; 40-pin header Pins 8 & 10 are disabled RP1 `serial0` (`/dev/ttyAMA0`) | Added `dtparam=uart0=on` in `/boot/usercfg.txt` + `99-ttyama0.rules` (`root:dialout 0660`) + reboot |
| 4 | Missing `PIL` on postmarketOS (`musl`) | `py3-pillow` not installed | `sudo apk add --no-cache py3-pillow` (`13.0.0`) |
| 5 | `No ACK` with single radio / no OTG | Single-radio LoRa had no peer listening to return `PKT_ACK` | Upgraded firmware to **4-way bridge** (`Wi-Fi SoftAP` + `BLE NUS` + `UART1` + `LoRa`) so Android & CM5 chat live immediately |
| 6 | CI `test/widget_test.dart` failure | `flutter create` generated boilerplate referencing `MyApp` instead of `CsemApp` | Removed boilerplate `test/widget_test.dart` in workflow + used `const ctStart` |
| 7 | CI AGP 8 `afterEvaluate` error | Root `android/build.gradle` fallback fired after project evaluation | Removed root hook; patched missing `namespace` directly in `.pub-cache` plugins using each manifest's own `package` |
| 8 | Stale Arduino linker error (`setup`/`loop`) | Interrupted compile left corrupt cached `.o` | Rebuilt with `arduino-cli compile --clean` |
| 9 | ESP32 core `3.3.12` BLE callback error | Removed legacy `esp_ble_gatts_cb_param_t*` overloads | Used clean `onConnect(BLEServer*)` / `onDisconnect(BLEServer*)` + live `getPeerMTU()` |
| 10 | Flash size for Wi-Fi + BLE + LoRa | Default `1.2 MB` app partition too tight for Wi-Fi + Bluedroid | Switched to `PartitionScheme=default_8MB` (`3.3 MB` app partition — 34% used!) |
| 11 | Transient Maven Central HTTP `429` | Shared GitHub runner IP rate-limited during `v0.4.0` Gradle build | Reran failed job on fresh runner → green in `5m26s` |
| 12 | Linux WebP preview UX gap | No tap-to-open viewer & potential `glycin` WebP flakiness | Added **`Pillow → PNG → Gdk.Texture`** decoding + full-screen Lightbox Viewer (`zoom 2x` + `save`) |
| 13 | CM5 `hwmon3: Undervoltage detected!` | Heavy display + 4G HAT load on existing PSU | Documented `5V/5A` PSU upgrade; kept `W-03` unplugged whenever ESP32 USB is connected |

---

## 11. Repository File Map

```text
SPhone/
├── csem_icon_1024.png                        # Official 1024x1024 black 'csem.' Geist Mono app icon
├── csem-messenger.svg                        # Scalable vector 'csem.' icon (CM5 Phosh)
├── csem-messenger.desktop                    # Linux app drawer launcher entry
├── csem_bridge/
│   └── csem_bridge.ino                       # ESP32-S3 N8R8 4-way bridge (UART1 + Wi-Fi + BLE + LoRa)
├── lora_core.py                              # CM5 ChaCha20-Poly1305 AEAD, framing, chunker & WebP
├── csem_app.py                               # CM5 CLI client (/dev/ttyAMA0 @ 115200)
├── csem_transport.py                         # CM5 multi-contact SQLite transport + ARQ
├── csem_gui.py                               # CM5 black Geist Mono GTK4/Libadwaita app + Lightbox
├── csem_android/                             # Flutter Android Companion (v0.4.0)
│   ├── pubspec.yaml                          # Deps + bundled Geist Mono font registration
│   ├── README.md                             # Local Flutter build instructions
│   ├── assets/
│   │   ├── fonts/GeistMono-{Regular,Medium,Bold}.ttf
│   │   └── icon/csem_icon.png                # Source icon for CI mipmap generation
│   ├── lib/
│   │   ├── lora_core.dart                    # Byte-for-byte Dart port of lora_core.py
│   │   ├── csem_transport.dart               # Tri-mode (BLE / Wi-Fi / USB) + multi-contact ARQ
│   │   └── main.dart                         # Black Geist Mono Material 3 UI + Contacts + Viewer
│   └── android/app/src/main/res/xml/
│       └── device_filter.xml                 # USB-OTG VID/PID filter (CP2102N, CH34x, ESP32-S3)
├── .github/workflows/
│   └── build-android-apk.yml                 # Automated CI: icon gen, AGP 8 patch, APK + Release
├── CSEM_Integration_and_Bringup_Report.pdf   # Complete illustrated engineering report (v6.0)
├── SPhone_Project_Knowledge.md               # Long-term SPhone vision & hardware notes
├── csec_core.py / csec_crypto.py             # Original CSEC time-window HMAC + AES-CBC prototype
└── client.py / server.py / sender.py / receiver.py / attack.py  # Early network/security experiments
```

---

## 12. Security & Public-Repository Hygiene

- **Zero secrets committed:** No SSH passwords and no raw 32-byte pre-shared keys (`~/.csem_key`) are stored anywhere in git history or the PDF report. Only the non-secret 8-character SHA-256 fingerprint prefix (e.g., `F50E636C`) is referenced for pairing verification.
- **No external servers:** Android's `INTERNET` permission is used exclusively for local TCP sockets to the ESP32-S3's own off-grid SoftAP (`192.168.4.1:4330`). Zero cloud endpoints, zero analytics, zero ads.
- **Cryptographic defense in depth:** Even across the local Wi-Fi AP (WPA2) and BLE links, every single message, image chunk, and ACK/NACK remains **ChaCha20-Poly1305 AEAD encrypted** with a fresh 96-bit CSPRNG nonce and AAD-bound packet type header.

---

## 13. Roadmap

- [x] Verify ESP32-S3 N8R8 + SX1278 433 MHz bridge firmware (`COM5`)
- [x] Enable CM5 RP1 UART0 (`/dev/ttyAMA0`) & verify live encrypted LoRa TX
- [x] Build CM5 CLI & native GTK4/Libadwaita Phosh messenger
- [x] Ship automated GitHub Actions Flutter Android APK pipeline (`v0.1.0` → `v0.4.0`)
- [x] Build 4-way off-grid relay (`UART1` + `Wi-Fi SoftAP` + `BLE NUS` + `LoRa`)
- [x] Verify live 2-way encrypted CM5 ↔ Android text & WebP image transfers with `✓ ACK`
- [x] Redesign both apps in pure black monochrome + `Geist Mono` + minimalist `csem.` icon
- [x] Add multi-device Contacts lists & full-screen Image Lightbox Viewers on both apps
- [ ] **Pair 2nd ESP32-S3 + Ra-02 node** for true kilometer-scale 433 MHz RF range testing (`SF7` vs `SF10–SF12`, RSSI/SNR logging)
- [ ] **Layer CSEC v2 time-window key rotation** directly over per-contact keys (`HMAC-SHA256(contact_psk, floor(now / 600))`)
- [ ] **Android SQLite persistence + QR-code contact key scanning**
- [ ] **Dedicated regulated 5V/5A PSU** on CM5 to clear `hwmon hwmon3` undervoltage warnings
- [ ] **Custom KiCad CM5 carrier PCB** integrating ESP32-S3, SX1278, battery management & enclosure
- [ ] **Multi-hop LoRa mesh routing** + automatic SIM7600G-H LTE fallback when cellular is available
