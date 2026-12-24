/*
 * CSEM 3-Way LoRa Bridge Firmware — ESP32-S3-DevKitC-1 Rev1 (N8R8) + SX1278 (Ra-02)
 *
 * Bridges encrypted CSEM binary frames ([0xAA, 0x55, len, ...payload...]) across:
 *   1. UART1 <-> Raspberry Pi CM5 (Pins 8/10 -> GPIO18 RX1 / GPIO17 TX1 @ 115200)
 *   2. Wi-Fi SoftAP TCP <-> Android Companion App (SSID: CSEM-LoRa-Bridge, 192.168.4.1:4330)
 *   3. SX1278 433 MHz LoRa RF <-> Remote CSEM Nodes
 *
 * Routing rules (no echo back to sender interface):
 *   - Frame from UART1 (CM5)     -> LoRa TX + Wi-Fi clients (Android)
 *   - Frame from Wi-Fi (Android) -> LoRa TX + UART1 (CM5)
 *   - Frame from LoRa RX         -> UART1 (CM5) + Wi-Fi clients (Android)
 *
 * Arduino IDE Settings:
 *   Board:            ESP32S3 Dev Module
 *   Flash Size:       8MB (64Mb)
 *   PSRAM:            OPI PSRAM
 *   USB CDC On Boot:  Disabled (COM/UART port) | Enabled (native USB port)
 *   Upload Speed:     115200
 *
 * Verified N8R8 Safe Pinout (avoids GPIOs 35-37 used by Octal PSRAM):
 *   SX1278 Ra-02 (STRICTLY 3.3V — NEVER 5V):
 *     MOSI=11, SCK=12, MISO=13, NSS=10, RST=4, DIO0=2
 *   UART1 (CM5 <-> ESP32-S3 @ 115200):
 *     CM5 Pin 8 (TXD) -> GPIO 18 (RX1)
 *     CM5 Pin 10 (RXD) -> GPIO 17 (TX1)
 */

#include <Arduino.h>
#include <SPI.h>
#include <LoRa.h>
#include <WiFi.h>

// ── Pin Definitions (N8R8 Safe Remapping) ────────────────────────────────────
static constexpr int LORA_MOSI = 11;
static constexpr int LORA_SCK  = 12;
static constexpr int LORA_MISO = 13;
static constexpr int LORA_SS   = 10;
static constexpr int LORA_RST  = 4;
static constexpr int LORA_DIO0 = 2;

static constexpr int UART_RX_PIN = 18;  // From CM5 Pin 8 (TXD)
static constexpr int UART_TX_PIN = 17;  // To   CM5 Pin 10 (RXD)
static constexpr uint32_t UART_BAUD = 115200;

// ── Off-Grid Wi-Fi SoftAP + TCP Bridge Config ────────────────────────────────
static const char*    AP_SSID     = "CSEM-LoRa-Bridge";
static const char*    AP_PASS     = "csem-lora-433";  // >= 8 chars for WPA2
static constexpr int  TCP_PORT    = 4330;
static constexpr int  MAX_CLIENTS = 2;

// ── LoRa Radio Configuration ─────────────────────────────────────────────────
static constexpr long LORA_FREQ      = 433E6;  // 433 MHz
static constexpr int  LORA_SF        = 7;      // Spreading Factor 7
static constexpr long LORA_BW        = 125E3;  // Bandwidth 125 kHz
static constexpr int  LORA_CR_DENOM  = 5;      // Coding Rate 4/5
static constexpr int  LORA_SYNC_WORD = 0x12;   // Private network sync word
static constexpr int  LORA_TX_POWER  = 17;     // dBm

// ── Binary Framing Protocol ──────────────────────────────────────────────────
static constexpr uint8_t  SYNC_BYTE_1      = 0xAA;
static constexpr uint8_t  SYNC_BYTE_2      = 0x55;
static constexpr size_t   MAX_PAYLOAD      = 255;
static constexpr uint32_t FRAME_TIMEOUT_MS = 1000;

enum class ParseState : uint8_t {
  WAIT_SYNC_1,
  WAIT_SYNC_2,
  WAIT_LEN,
  READ_PAYLOAD
};

struct FrameParser {
  ParseState state       = ParseState::WAIT_SYNC_1;
  uint8_t    buf[MAX_PAYLOAD];
  uint8_t    expectedLen = 0;
  uint8_t    bytesRead   = 0;
  uint32_t   lastByteMs  = 0;

  void reset() {
    state       = ParseState::WAIT_SYNC_1;
    expectedLen = 0;
    bytesRead   = 0;
  }

  bool checkTimeout(const char* label) {
    if (state != ParseState::WAIT_SYNC_1 && (millis() - lastByteMs > FRAME_TIMEOUT_MS)) {
      Serial.printf("[%s] Frame timeout (%u/%u bytes), resetting\n",
                    label, bytesRead, expectedLen);
      reset();
      return true;
    }
    return false;
  }

  // Feeds one byte; returns true when a complete frame is ready in buf[0..outLen-1]
  bool feed(uint8_t b, uint8_t& outLen) {
    lastByteMs = millis();
    switch (state) {
      case ParseState::WAIT_SYNC_1:
        if (b == SYNC_BYTE_1) state = ParseState::WAIT_SYNC_2;
        break;
      case ParseState::WAIT_SYNC_2:
        if (b == SYNC_BYTE_2) {
          state = ParseState::WAIT_LEN;
        } else if (b != SYNC_BYTE_1) {
          state = ParseState::WAIT_SYNC_1;
        }
        break;
      case ParseState::WAIT_LEN:
        if (b == 0) {
          reset();
        } else {
          expectedLen = b;
          bytesRead   = 0;
          state       = ParseState::READ_PAYLOAD;
        }
        break;
      case ParseState::READ_PAYLOAD:
        buf[bytesRead++] = b;
        if (bytesRead >= expectedLen) {
          outLen = expectedLen;
          state  = ParseState::WAIT_SYNC_1;
          expectedLen = 0;
          bytesRead   = 0;
          return true;
        }
        break;
    }
    return false;
  }
};

static WiFiServer  tcpServer(TCP_PORT);
static WiFiClient  tcpClients[MAX_CLIENTS];
static FrameParser tcpParsers[MAX_CLIENTS];
static FrameParser uartParser;
static uint8_t     loraRxBuf[MAX_PAYLOAD];
static bool        loraReady = false;

static void writeFramedToUart(const uint8_t* data, uint8_t len) {
  uint8_t hdr[3] = { SYNC_BYTE_1, SYNC_BYTE_2, len };
  Serial1.write(hdr, sizeof(hdr));
  Serial1.write(data, len);
  Serial1.flush();
}

static void writeFramedToWifi(const uint8_t* data, uint8_t len, int skipClientIdx = -1) {
  uint8_t hdr[3] = { SYNC_BYTE_1, SYNC_BYTE_2, len };
  for (int i = 0; i < MAX_CLIENTS; ++i) {
    if (i == skipClientIdx) continue;
    if (tcpClients[i] && tcpClients[i].connected()) {
      tcpClients[i].write(hdr, sizeof(hdr));
      tcpClients[i].write(data, len);
      tcpClients[i].flush();
    }
  }
}

static void transmitLoRa(const uint8_t* data, uint8_t len) {
  if (!loraReady || len == 0) return;
  uint32_t t0 = millis();
  LoRa.beginPacket();
  LoRa.write(data, len);
  int ok = LoRa.endPacket(false);  // Blocking TX
  uint32_t elapsed = millis() - t0;
  LoRa.receive();  // Immediately resume continuous RX

  if (ok) {
    Serial.printf("[LoRa TX] %u bytes in %lu ms\n", len, (unsigned long)elapsed);
  } else {
    Serial.printf("[LoRa TX] ERROR sending %u bytes\n", len);
  }
}

static void handleNewWifiClients() {
  if (!tcpServer.hasClient()) return;
  WiFiClient incoming = tcpServer.accept();
  if (!incoming) return;
  incoming.setNoDelay(true);  // Zero Nagle delay for fast 34B ACKs

  for (int i = 0; i < MAX_CLIENTS; ++i) {
    if (!tcpClients[i] || !tcpClients[i].connected()) {
      if (tcpClients[i]) tcpClients[i].stop();
      tcpClients[i] = incoming;
      tcpParsers[i].reset();
      Serial.printf("[WiFi TCP] Client #%d connected (%s)\n",
                    i, incoming.remoteIP().toString().c_str());
      return;
    }
  }
  Serial.println("[WiFi TCP] Max clients reached, rejecting extra client");
  incoming.stop();
}

static void pollWifiClients() {
  for (int i = 0; i < MAX_CLIENTS; ++i) {
    if (!tcpClients[i]) continue;
    if (!tcpClients[i].connected()) {
      Serial.printf("[WiFi TCP] Client #%d disconnected\n", i);
      tcpClients[i].stop();
      tcpParsers[i].reset();
      continue;
    }
    tcpParsers[i].checkTimeout("WiFi TCP");
    while (tcpClients[i].available() > 0) {
      uint8_t b = (uint8_t)tcpClients[i].read();
      uint8_t frameLen = 0;
      if (tcpParsers[i].feed(b, frameLen)) {
        Serial.printf("[WiFi->Relay] %u bytes (client #%d)\n", frameLen, i);
        // Forward to CM5 (UART1), other Wi-Fi clients, and transmit over LoRa 433 MHz
        writeFramedToUart(tcpParsers[i].buf, frameLen);
        writeFramedToWifi(tcpParsers[i].buf, frameLen, i);
        transmitLoRa(tcpParsers[i].buf, frameLen);
        return;  // Yield so LoRa RX stays responsive
      }
    }
  }
}

static void pollUartFromCM5() {
  uartParser.checkTimeout("UART1");
  while (Serial1.available() > 0) {
    uint8_t b = (uint8_t)Serial1.read();
    uint8_t frameLen = 0;
    if (uartParser.feed(b, frameLen)) {
      Serial.printf("[UART1->Relay] %u bytes\n", frameLen);
      // Forward to connected Android Wi-Fi clients and transmit over LoRa 433 MHz
      writeFramedToWifi(uartParser.buf, frameLen);
      transmitLoRa(uartParser.buf, frameLen);
      return;
    }
  }
}

static void pollLoRaReceive() {
  if (!loraReady) return;
  int packetSize = LoRa.parsePacket();
  if (packetSize <= 0) return;

  uint8_t count = 0;
  while (LoRa.available()) {
    int c = LoRa.read();
    if (c < 0) break;
    if (count < MAX_PAYLOAD) {
      loraRxBuf[count++] = (uint8_t)c;
    }
  }
  if (count == 0) return;

  // Forward incoming LoRa packet to BOTH CM5 (UART1) and Android (Wi-Fi TCP)
  writeFramedToUart(loraRxBuf, count);
  writeFramedToWifi(loraRxBuf, count);

  Serial.printf("[LoRa RX] %u bytes | RSSI: %d dBm | SNR: %.2f dB\n",
                count, LoRa.packetRssi(), LoRa.packetSnr());
}

void setup() {
  Serial.begin(115200);
  delay(800);
  Serial.println();
  Serial.println("[ESP32-S3 N8R8] Booting CSEM 3-Way Bridge (UART1 + WiFi AP + LoRa)...");

  // 1. Configure UART1 to CM5 (never log debug text on Serial1)
  Serial1.setRxBufferSize(1024);
  Serial1.begin(UART_BAUD, SERIAL_8N1, UART_RX_PIN, UART_TX_PIN);
  Serial.printf("[UART1] Ready @ %lu baud (RX=GPIO%d, TX=GPIO%d)\n",
                (unsigned long)UART_BAUD, UART_RX_PIN, UART_TX_PIN);

  // 2. Start off-grid Wi-Fi SoftAP + TCP server for Android companion app
  WiFi.mode(WIFI_AP);
  bool apOk = WiFi.softAP(AP_SSID, AP_PASS, 6, 0, 4);
  tcpServer.begin();
  tcpServer.setNoDelay(true);
  if (apOk) {
    Serial.printf("[WiFi AP] Ready | SSID: %s | IP: %s | TCP Port: %d\n",
                  AP_SSID, WiFi.softAPIP().toString().c_str(), TCP_PORT);
  } else {
    Serial.println("[WiFi AP] ERROR starting SoftAP!");
  }

  // 3. Initialize remapped SX1278 SPI bus (avoids N8R8 Octal PSRAM GPIOs 35-37)
  SPI.begin(LORA_SCK, LORA_MISO, LORA_MOSI, LORA_SS);
  LoRa.setPins(LORA_SS, LORA_RST, LORA_DIO0);

  for (int attempt = 1; attempt <= 5; ++attempt) {
    if (LoRa.begin(LORA_FREQ)) {
      loraReady = true;
      break;
    }
    Serial.printf("[SX1278] Init attempt %d/5 failed...\n", attempt);
    delay(500);
  }

  if (!loraReady) {
    Serial.println("[ERROR] SX1278 NOT detected! Check 3.3V & SPI wiring.");
    while (true) { delay(1000); }
  }

  LoRa.setSpreadingFactor(LORA_SF);
  LoRa.setSignalBandwidth(LORA_BW);
  LoRa.setCodingRate4(LORA_CR_DENOM);
  LoRa.setSyncWord(LORA_SYNC_WORD);
  LoRa.enableCrc();
  LoRa.setTxPower(LORA_TX_POWER);
  LoRa.receive();

  Serial.println("[ESP32-S3 N8R8] SX1278 initialized at 433 MHz!");
  Serial.println("[ESP32-S3 N8R8] Config: SF7 | BW 125 kHz | CR 4/5 | SyncWord 0x12 | CRC ON");
}

void loop() {
  handleNewWifiClients();
  pollLoRaReceive();
  pollUartFromCM5();
  pollWifiClients();
}
