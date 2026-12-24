/*
 * CSEM LoRa Bridge Firmware — ESP32-S3-DevKitC-1 Rev1 (N8R8) + SX1278 (Ra-02)
 *
 * Arduino IDE Settings:
 *   Board:            ESP32S3 Dev Module
 *   PSRAM:            OPI PSRAM
 *   USB CDC On Boot:  Disabled (if plugged into the "COM"/"UART" USB port)
 *                     Enabled  (if plugged into the native "USB" port)
 *   Upload Speed:     115200 (most reliable for flashing)
 *
 * Required Library (Library Manager):
 *   "LoRa" by Sandeep Mistry
 *
 * Verified N8R8 Safe Pinout (avoids GPIOs 35-37 used by Octal PSRAM):
 *   SX1278 Ra-02 (STRICTLY 3.3V — NEVER 5V):
 *     MOSI  -> GPIO 11
 *     SCK   -> GPIO 12
 *     MISO  -> GPIO 13
 *     NSS   -> GPIO 10
 *     RST   -> GPIO 4
 *     DIO0  -> GPIO 2
 *
 *   UART1 (Raspberry Pi CM5 <-> ESP32-S3 @ 115200):
 *     CM5 Pin 8  (TXD) -> ESP32-S3 GPIO 18 (RX1)
 *     CM5 Pin 10 (RXD) -> ESP32-S3 GPIO 17 (TX1)
 *     GND              -> GND (common ground required)
 *
 * UART1 Binary Framing Protocol:
 *   [0xAA, 0x55, len, ...payload (len bytes)...]
 */

#include <Arduino.h>
#include <SPI.h>
#include <LoRa.h>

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

// ── LoRa Radio Configuration ─────────────────────────────────────────────────
static constexpr long     LORA_FREQ       = 433E6;  // 433 MHz
static constexpr int      LORA_SF         = 7;      // Spreading Factor 7
static constexpr long     LORA_BW         = 125E3;  // Bandwidth 125 kHz
static constexpr int      LORA_CR_DENOM   = 5;      // Coding Rate 4/5
static constexpr int      LORA_SYNC_WORD  = 0x12;   // Private network sync word
static constexpr int      LORA_TX_POWER   = 17;     // dBm (PA_BOOST max safe default)

// ── UART Frame Protocol Constants ────────────────────────────────────────────
static constexpr uint8_t  SYNC_BYTE_1 = 0xAA;
static constexpr uint8_t  SYNC_BYTE_2 = 0x55;
static constexpr size_t   MAX_PAYLOAD = 255;        // SX1278 FIFO max packet size
static constexpr uint32_t FRAME_TIMEOUT_MS = 1000;  // Generous for loose breadboard wires

// ── UART1 Parser State Machine ───────────────────────────────────────────────
enum class ParseState : uint8_t {
  WAIT_SYNC_1,
  WAIT_SYNC_2,
  WAIT_LEN,
  READ_PAYLOAD
};

static ParseState parseState = ParseState::WAIT_SYNC_1;
static uint8_t    txBuf[MAX_PAYLOAD];
static uint8_t    rxBuf[MAX_PAYLOAD];
static uint8_t    expectedLen = 0;
static uint8_t    bytesRead   = 0;
static uint32_t   lastByteMs  = 0;

static bool loraReady = false;

static void resetParser() {
  parseState  = ParseState::WAIT_SYNC_1;
  expectedLen = 0;
  bytesRead   = 0;
}

static void transmitLoRaFrame(const uint8_t* data, uint8_t len) {
  if (!loraReady || len == 0) return;

  uint32_t t0 = millis();
  LoRa.beginPacket();
  LoRa.write(data, len);
  int ok = LoRa.endPacket(false);  // Blocking TX
  uint32_t elapsed = millis() - t0;

  // Immediately return to continuous RX so we don't miss ACKs
  LoRa.receive();

  if (ok) {
    Serial.printf("[LoRa TX] %u bytes in %lu ms\n", len, (unsigned long)elapsed);
  } else {
    Serial.printf("[LoRa TX] ERROR sending %u bytes\n", len);
  }
}

static void pollUartFromCM5() {
  // Recover cleanly if a loose wire dropped bytes mid-frame
  if (parseState != ParseState::WAIT_SYNC_1 && (millis() - lastByteMs > FRAME_TIMEOUT_MS)) {
    Serial.printf("[UART1] Frame timeout in state %u (got %u/%u bytes), resetting\n",
                  (unsigned)parseState, bytesRead, expectedLen);
    resetParser();
  }

  while (Serial1.available() > 0) {
    uint8_t b = (uint8_t)Serial1.read();
    lastByteMs = millis();

    switch (parseState) {
      case ParseState::WAIT_SYNC_1:
        if (b == SYNC_BYTE_1) {
          parseState = ParseState::WAIT_SYNC_2;
        }
        break;

      case ParseState::WAIT_SYNC_2:
        if (b == SYNC_BYTE_2) {
          parseState = ParseState::WAIT_LEN;
        } else if (b != SYNC_BYTE_1) {
          parseState = ParseState::WAIT_SYNC_1;
        }
        break;

      case ParseState::WAIT_LEN:
        if (b == 0) {
          // Zero-length frame ignored
          resetParser();
        } else {
          expectedLen = b;
          bytesRead   = 0;
          parseState  = ParseState::READ_PAYLOAD;
        }
        break;

      case ParseState::READ_PAYLOAD:
        txBuf[bytesRead++] = b;
        if (bytesRead >= expectedLen) {
          uint8_t lenToSend = expectedLen;
          resetParser();
          transmitLoRaFrame(txBuf, lenToSend);
          // Process remaining serial bytes on next loop so we service LoRa RX promptly
          return;
        }
        break;
    }
  }
}

static void pollLoRaReceive() {
  if (!loraReady) return;

  int packetSize = LoRa.parsePacket();
  if (packetSize <= 0) return;

  size_t count = 0;
  while (LoRa.available()) {
    int c = LoRa.read();
    if (c < 0) break;
    if (count < MAX_PAYLOAD) {
      rxBuf[count++] = (uint8_t)c;
    }
  }

  if (count == 0) return;

  // Forward raw framed packet to CM5 over UART1: [0xAA, 0x55, len, ...payload...]
  uint8_t header[3] = { SYNC_BYTE_1, SYNC_BYTE_2, (uint8_t)count };
  Serial1.write(header, sizeof(header));
  Serial1.write(rxBuf, count);
  Serial1.flush();

  Serial.printf("[LoRa RX] %u bytes | RSSI: %d dBm | SNR: %.2f dB\n",
                (unsigned)count, LoRa.packetRssi(), LoRa.packetSnr());
}

void setup() {
  // USB debug Serial Monitor
  Serial.begin(115200);
  delay(800);  // Give USB Serial Monitor time to attach after reset
  Serial.println();
  Serial.println("[ESP32-S3 N8R8] Booting CSEM LoRa Bridge...");

  // Configure UART1 to Raspberry Pi CM5 (never log debug text to Serial1)
  Serial1.setRxBufferSize(1024);
  Serial1.begin(UART_BAUD, SERIAL_8N1, UART_RX_PIN, UART_TX_PIN);
  Serial.printf("[UART1] Ready @ %lu baud (RX=GPIO%d, TX=GPIO%d)\n",
                (unsigned long)UART_BAUD, UART_RX_PIN, UART_TX_PIN);

  // Initialize remapped SPI bus (avoids N8R8 Octal PSRAM GPIOs 35-37)
  SPI.begin(LORA_SCK, LORA_MISO, LORA_MOSI, LORA_SS);
  LoRa.setPins(LORA_SS, LORA_RST, LORA_DIO0);

  // Try initializing SX1278 with generous retries in case jumper wires settle on power-up
  for (int attempt = 1; attempt <= 5; ++attempt) {
    if (LoRa.begin(LORA_FREQ)) {
      loraReady = true;
      break;
    }
    Serial.printf("[SX1278] Init attempt %d/5 failed — checking SPI/3.3V wiring...\n", attempt);
    delay(500);
  }

  if (!loraReady) {
    Serial.println("[ERROR] SX1278 NOT detected! Check:");
    Serial.println("  1. Ra-02 VCC is on 3.3V (NEVER 5V) and GND is connected");
    Serial.println("  2. SPI wires: MOSI=11, SCK=12, MISO=13, NSS=10, RST=4, DIO0=2");
    Serial.println("  3. Breadboard jumper seating");
    while (true) {
      delay(1000);
    }
  }

  // Apply CSEM radio configuration
  LoRa.setSpreadingFactor(LORA_SF);
  LoRa.setSignalBandwidth(LORA_BW);
  LoRa.setCodingRate4(LORA_CR_DENOM);
  LoRa.setSyncWord(LORA_SYNC_WORD);
  LoRa.enableCrc();
  LoRa.setTxPower(LORA_TX_POWER);

  // Start continuous receive mode
  LoRa.receive();

  Serial.println("[ESP32-S3 N8R8] SX1278 initialized at 433 MHz!");
  Serial.println("[ESP32-S3 N8R8] Config: SF7 | BW 125 kHz | CR 4/5 | SyncWord 0x12 | CRC ON");
}

void loop() {
  pollLoRaReceive();
  pollUartFromCM5();
}
