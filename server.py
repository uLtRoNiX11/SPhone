import hmac
import json
import socket

from csec_crypto import *

HOST = "127.0.0.1"
PORT = 6000

keyword = "apollo"
base_secret = generate_base_secret(keyword)

seen_ids = set()

server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
server.bind((HOST, PORT))
server.listen(1)

print("Server listening...")

conn, addr = server.accept()
print(f"Connected by {addr}")

while True:
    data = conn.recv(4096)

    if not data:
        break

    packet = json.loads(data.decode())

    message_id = packet["id"]

    # --- REPLAY PROTECTION ---
    if message_id in seen_ids:
        print("Replay attack detected. Message rejected.")
        continue

    seen_ids.add(message_id)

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

            expected_mac = generate_hmac(session_key, iv, ciphertext)

            if not hmac.compare_digest(expected_mac, received_mac):
                continue

            message = decrypt_message(session_key, iv, ciphertext)
            break

        except:
            continue

    if message:
        print("Received:", message)
    else:
        print("Failed to decrypt or tampered.")

conn.close()
