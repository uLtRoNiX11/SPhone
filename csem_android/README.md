# CSEM Android Companion App (Flutter)

Byte-for-byte wire-compatible companion app for the **Raspberry Pi CM5 (`csem_gui.py`) + ESP32-S3 N8R8 + SX1278 Ra-02 (433 MHz)** messenger.

> **Status:** Source files written and protocol-matched to `lora_core.py`. Flutter & Android SDK are not yet installed on this Windows PC, so APK compilation has not been run yet.

## Protocol Compatibility
- **UART Framing (USB-OTG @ 115200):** `[0xAA, 0x55, len, ...payload...]`
- **Encryption:** `ChaCha20-Poly1305` AEAD, 12-byte CSPRNG nonce (`Random.secure()`), AAD = `[version, pkt_type]`
- **Packet Types:** `0x01 DATA_TEXT`, `0x02 DATA_IMG`, `0x03 ACK`, `0x04 NACK`
- **Chunk Size:** `200 B` (max on-air packet `236 B` ≤ `255 B` SX1278 FIFO)
- **Images:** Adaptive WebP (`≤ 160 px`, targeting `≤ 6 KB`)

## Setup Steps (When You Install Flutter)
1. Install **Flutter SDK** + **Android Studio** (with Android SDK & USB drivers).
2. Inside this folder (`csem_android/`), generate the native Android wrapper files:
   ```powershell
   flutter create --platforms=android .
   flutter pub get
   ```
3. In `android/app/src/main/AndroidManifest.xml`, attach `device_filter.xml` to `MainActivity` so Android auto-prompts for USB-OTG permission when your second ESP32-S3 bridge is plugged in:
   ```xml
   <intent-filter>
       <action android:name="android.hardware.usb.action.USB_DEVICE_ATTACHED" />
   </intent-filter>
   <meta-data
       android:name="android.hardware.usb.action.USB_DEVICE_ATTACHED"
       android:resource="@xml/device_filter" />
   ```
4. Flash the exact same `../csem_bridge/csem_bridge.ino` onto a **second** ESP32-S3 N8R8 + Ra-02 (433 MHz antenna attached!).
5. Run on your Android phone:
   ```powershell
   flutter run
   ```
6. Tap the **shield icon** → paste the 64-hex-char key from the CM5 (`cat ~/.csem_key`).
   Confirm the fingerprint matches **`F50E636C`** on both devices — then send your first two-way encrypted LoRa message!
