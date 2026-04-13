import json
import time

from csec_crypto import *

keyword = "apollo"

base_secret = generate_base_secret(keyword)
window = get_time_window()
session_key = generate_session_key(base_secret, window)

message = input("Enter message: ")

iv, encrypted = encrypt_message(session_key, message)

# --- MESSAGE ID (for replay protection) ---
message_id = str(time.time())

# --- HMAC ---
mac = generate_hmac(session_key, iv, encrypted)

packet = {
    "id": message_id,
    "iv": iv.hex(),
    "ciphertext": encrypted.hex(),
    "mac": mac.hex(),
}

# Simulate sending
with open("packet.json", "w") as f:
    json.dump(packet, f)

print("Message sent (secure).")
