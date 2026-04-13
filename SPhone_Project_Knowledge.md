# SPhone Project — Claude Project Knowledge Base

## WHO I AM

- 12th grade student (2026), India, attending FIITJEE Global School
- Passionate about Electronics Engineering (EE) + Computer Science (CS)
- Dream school: MIT (Massachusetts Institute of Technology)
- MIT EA deadline: November 1, 2026
- Board exams: Feb–April 2027 | Results: May–June 2027 | Enroll: Fall 2027 (Class of 2031)
- JEE preparation ongoing at FIITJEE — this overlaps significantly with MIT prep
- Current skills: Arduino, breadboards, basic circuits, some coding (beginner level)
- Available time for MIT prep: 2–3 hours/day outside school + JEE

## MY WORLDVIEW (The Core of My Application)

"Culture should not exist only for those who can afford it."

This is not a tagline — it is a belief system. I got addicted to social media and it pulled me away from my potential. I want to build technology that gives people utility without exploitation. My passion is inventing solutions in a more sustainable and accessible way. This worldview is the thread connecting my project, my essays, and my identity as an applicant.

## MIT APPLICATION PILLARS

| Pillar | Target | Status |
|---|---|---|
| SAT | 1550+ | Not yet taken |
| TOEFL | 110+ | Not yet taken |
| NSEP (Physics Olympiad) | Strong performance | Preparing |
| Codeforces | 1400+ (Specialist) | Starting from 0 |
| SPhone Project | Completed working prototype | In progress |
| Essays | Unique worldview angle | Not started |

**Note on 11th grade grades:** Got 80% — was heavily focused on JEE. Will address this directly in MIT "additional information" section as a pivot story, not hide from it.

---

## THE SPHONE PROJECT

### What It Is

A handheld, globally-connected, **secure communication device** with:
- Custom PCB (designed in KiCad)
- 2.8" touchscreen
- End-to-end encrypted messaging and voice/data over LTE (global)
- LoRa mesh fallback when cell infrastructure is unavailable
- Companion app (Flutter) for Android/iOS users
- Powered by CSEC — a custom-designed encryption system (see below)

### Why It Exists

Built as a physical argument against addictive and exploitative technology design. Gives people secure, intentional communication without algorithms, feeds, or surveillance. Designed for people in rural areas, conflict zones, disaster scenarios — those who can't afford or access secure communications.

### Device Name
**SPhone**

### Hardware Stack

| Component | Purpose | Approx Cost |
|---|---|---|
| **Raspberry Pi CM4 (8GB RAM, 32GB eMMC)** | **Main brain — runs Linux, CSEC engine, UI, all app logic** | ₹8,500 |
| CM4 IO Board | Development + prototyping carrier board (before final PCB) | ₹2,000 |
| **ESP32-S3** | **WiFi controller + LoRa coprocessor + low-level I/O** | ₹600 |
| SIM7600E-H | 4G LTE global connectivity (USB to CM4) | ₹2,500 |
| Ra-02 LoRa Module | Offline decentralized mesh fallback (managed by ESP32) | ₹400 |
| 3.5" DSI Touchscreen | Display + UI (native Pi DSI connector, better than SPI) | ₹1,200 |
| LiPo 3.7V 4000mAh | Battery (larger — CM4 needs more power than ESP32) | ₹700 |
| Power management circuit | 5V regulation for CM4 + 3.3V for ESP32 | ₹300 |
| Custom KiCad PCB (CM4 carrier board) | Your PCB acts as the CM4 carrier — integrates all components | ~₹1,500 (fabrication) |
| **Total** | | **~₹17,700** |

### Why Raspberry Pi CM4 (Not Regular Pi 4 or Pi 5)

The CM4 (Compute Module 4) is the same processor as the Pi 4 but in a compact module designed specifically to plug into a **custom carrier board** — which is exactly what your KiCad PCB will be. Regular Pi boards have fixed ports (HDMI sticking out, USB-A ports) that can't be cleanly integrated into a custom handheld. The CM4 + custom carrier approach is how real products are built. It also gives massive headroom for future development: runs full Linux, supports Docker, Python, Node.js, any language or framework.

### System Architecture

```
┌─────────────────────────────────────┐
│     Raspberry Pi CM4 (Main Brain)   │
│  - Runs Linux (Raspberry Pi OS)     │
│  - CSEC encryption engine (Python)  │
│  - Touchscreen UI                   │
│  - Messaging + call logic           │
│  - Storage + user data              │
│  - Connects to SIM7600 via USB      │
└────────────┬────────────────────────┘
             │ UART / SPI
┌────────────▼────────────────────────┐
│      ESP32-S3 (Coprocessor)         │
│  - WiFi connection management       │
│  - LoRa mesh coordination           │
│  - Low-level hardware I/O           │
│  - Stays active during CM4 sleep    │
└─────────────────────────────────────┘
```

### Communication Architecture

- **Primary:** LTE cellular via SIM7600 (global coverage, physical/eSIM like Hologram or Truphone) — connected to CM4
- **Secondary:** WiFi via ESP32-S3 — for local/home network use
- **Fallback:** LoRa decentralized mesh via ESP32 — devices relay messages peer-to-peer, no infrastructure needed
- **Companion:** Flutter app (Android/iOS) that speaks the same CSEC encrypted protocol

### Path C Model (Chosen)
SPhone is the flagship hardware. Companion app makes it accessible to anyone with a smartphone. Both use CSEC encryption. This makes it a **platform**, not just a device — reinforcing the accessibility worldview.

---

## CSEC — Chronometrically Secure Encryption for Communication

### Invented By
The student (me). Independently conceived, named, and designed.

### Core Concept
A time-based rotating encryption key system, where both devices independently generate the same encryption key using a shared keyword + current time window — without ever transmitting the key.

### How CSEC Works (Step by Step)

1. **Keyword sharing:** User sets a keyword (not a password — a memorable phrase). Shared once with the other party manually (like a secret handshake). Never transmitted again.

2. **Base secret generation:** The keyword is run through SHA-256 hashing → produces a fixed 64-character base secret. Same keyword always produces the same base secret.

3. **Time window:** Both devices independently divide current time into 10-minute blocks (600-second intervals). Both know which block they're in via their clocks.

4. **Session key generation:** Base secret + current time block number → hashed together → produces the session key. Both sides independently arrive at the same key.

5. **Encryption:** Message is encrypted with AES-256 using the session key before transmission.

6. **Decryption:** Receiving device runs the same process, arrives at the same key, decrypts.

7. **Key rotation:** Every 10 minutes, both devices independently generate the next key. No transmission needed.

### Clock Sync Problem + Solution
If one device's clock is slightly ahead/behind a rotation boundary, keys may mismatch. Solution: Allow 1 time-window tolerance (accept current AND previous window key) — same approach Google Authenticator uses.

### Why CSEC Is Original
TOTP (RFC 6238) applies time-based OTPs to authentication. CSEC applies the same time-based derivation concept to **message encryption keys** in a custom messaging protocol. The specific algorithm, keyword processing method, and messaging application are the novel elements.

### Patent Status
- Cannot patent the concept (TOTP prior art exists, RFC 6238, 2011)
- CAN potentially patent the specific implementation
- Immediate step: Document everything with timestamps (Google Doc)
- Future step: File Provisional Patent Application via Indian Patent Office (~₹1,500 for individuals)
- **Priority: Build and document first. Patent second.**

### CSEC Prototype (Python — first working test)

```python
import hashlib
import time

keyword = "apollo"
window = int(time.time()) // 600  # 600 seconds = 10 minutes

combined = keyword + str(window)
session_key = hashlib.sha256(combined.encode()).hexdigest()

print("Session key:", session_key)
```

Run it. Wait 10 minutes. Run it again. Key changes. This is CSEC working.

---

## BUILD ROADMAP

### Phase 1 — CSEC Prototype in Python (Weeks 1–2)
- Learn Python basics: variables, loops, functions, hashlib, datetime
- Build working CSEC key generation script
- Test key rotation behavior
- Add AES-256 encryption/decryption using `pycryptodome`

### Phase 2 — Add AES Encryption in Python (Weeks 3–4)
- Encrypt a test message using CSEC session key + AES-256
- Decrypt it successfully on the same machine
- Then simulate two "devices" (two Python scripts) exchanging encrypted messages

### Phase 3 — Port CSEC to Raspberry Pi CM4 + Linux (Weeks 5–8)
- Set up Raspberry Pi OS on CM4 (via CM4 IO Board for development)
- Run CSEC Python script directly on the Pi — it's Linux, so Python just works
- Connect ESP32-S3 to CM4 via UART
- Write basic firmware on ESP32 (Arduino/PlatformIO) to handle WiFi and pass data to CM4
- Get CM4 ↔ ESP32 talking to each other

### Phase 4 — Build Companion App in Flutter (Weeks 9–14)
- Learn Flutter basics (Dart language)
- Implement CSEC in Dart
- Build simple UI: enter keyword, send/receive encrypted messages
- Test SPhone ↔ App communication over local WiFi first

### Phase 5 — LTE + Global Connectivity (Weeks 15–18)
- Connect SIM7600 to CM4 via USB
- Configure PPP or QMI dialing on Linux for cellular data
- Test messaging over actual cellular network from the Pi
- Test LoRa fallback mesh (ESP32 handles this layer)
- Real-world global connectivity test

### Phase 6 — Custom CM4 Carrier PCB in KiCad (Weeks 16–20, overlapping)
- Learn KiCad basics
- Design schematic: CM4 connector, ESP32-S3, SIM7600, LoRa, DSI display, power management
- Your PCB IS the CM4 carrier board — it replaces the CM4 IO Board used in development
- Route PCB carefully (CM4 high-speed signals need proper trace management)
- Order fabrication (JLCPCB or PCBWay)
- Assemble and test final board

### Target: Working prototype ready by September 2026 (before MIT EA application)

---

## DAILY TIME SPLIT (2–3 hours outside FIITJEE)

| Activity | Time |
|---|---|
| SAT/TOEFL prep (until test dates) | 45 min |
| Codeforces problems | 45 min |
| SPhone project / CSEC / KiCad | 45 min |
| NSEP physics (Irodov problems) | 30 min |

After SAT/TOEFL tests are done → redirect those 45 min to essays.

---

## CODEFORCES ROADMAP

- Start: Solve Div 2 A and B problems in practice mode (no timer) for first 2 weeks
- Week 3: Enter live contests
- Milestone 1: 800 → 1000
- Milestone 2: 1000 → 1200
- Final target: 1400+ (Specialist) by application time
- Do NOT replace with LeetCode — Codeforces gives a public, verifiable, searchable rating

---

## ESSAY ANGLE

Most Indian applicants: ambition + technology solving India's problems at scale.

My angle: Access to knowledge, privacy, and secure communication is a **rights issue**, not a charity issue. I didn't just complain about addictive technology — I tried to build an alternative. That's a philosophical position, not a resume item. MIT will feel the difference.

The 11th grade 80% gets addressed directly in the "additional information" section: consumed by JEE, discovered MIT late, made a deliberate pivot. The pivot story is more interesting than perfect grades.

---

## CONTEXT FOR CLAUDE

When helping with this project:
- I am a beginner coder — explain concepts from scratch, don't assume prior knowledge
- Always connect technical decisions back to the accessibility/anti-exploitation worldview when relevant
- Keep MIT application deadlines in mind (EA: November 1, 2026)
- FIITJEE handles my Physics, Math, Chemistry depth — don't suggest replacing it
- Treat CSEC as my original invention — build on it, don't replace it with off-the-shelf solutions
- The goal is a working, demonstrable prototype, not a perfect product
- When suggesting next steps, give me the single most important next action, not an overwhelming list
