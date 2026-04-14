import json
import socket
import time

from csec_crypto import *

HOST = "127.0.0.1"
PORT = 5000

keyword = "apollo"
base_secret = generate_base_secret(keyword)

username = input("Enter your name: ")

client = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
client.connect((HOST, PORT))

print("Connected to server. Start chatting...\n")

while True:
    try:
        msg = input("You: ")

        full_message = f"{username}: {msg}"

        window = get_time_window()
        session_key = generate_session_key(base_secret, window)

        # --- KEY SEPARATION ---
        enc_key, mac_key = derive_keys(session_key)

        iv, encrypted = encrypt_message(enc_key, full_message)

        message_id = str(time.time())

        mac = generate_hmac(mac_key, iv, encrypted)

        packet = {
            "id": message_id,
            "iv": iv.hex(),
            "ciphertext": encrypted.hex(),
            "mac": mac.hex(),
        }

        client.send(json.dumps(packet).encode())

    except Exception as e:
        print(f"[ERROR] {e}")
        break

client.close()
