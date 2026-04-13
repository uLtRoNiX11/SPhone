import hmac
import json
import os

from csec_crypto import *

keyword = "apollo"

base_secret = generate_base_secret(keyword)

# --- LOAD SEEN IDS (persistent storage) ---
SEEN_FILE = "seen_ids.json"

if os.path.exists(SEEN_FILE):
    with open(SEEN_FILE, "r") as f:
        seen_ids = set(json.load(f))
else:
    seen_ids = set()

# --- LOAD PACKET ---
with open("packet.json", "r") as f:
    packet = json.load(f)

message_id = packet["id"]

# --- REPLAY PROTECTION ---
if message_id in seen_ids:
    print("Replay attack detected. Message rejected.")
    exit()

# Add ID and SAVE immediately (important)
seen_ids.add(message_id)

with open(SEEN_FILE, "w") as f:
    json.dump(list(seen_ids), f)

iv = bytes.fromhex(packet["iv"])
ciphertext = bytes.fromhex(packet["ciphertext"])
received_mac = bytes.fromhex(packet["mac"])

# --- TIME TOLERANCE ---
current_window = get_time_window()

possible_windows = [current_window, current_window - 1]

message = None

for w in possible_windows:
    try:
        session_key = generate_session_key(base_secret, w)

        # --- VERIFY HMAC ---
        expected_mac = generate_hmac(session_key, iv, ciphertext)

        if not hmac.compare_digest(expected_mac, received_mac):
            continue

        # --- DECRYPT ---
        message = decrypt_message(session_key, iv, ciphertext)
        break

    except:
        continue

# --- OUTPUT ---
if message:
    print("Received message:", message)
else:
    print("Failed to decrypt or message was tampered.")
