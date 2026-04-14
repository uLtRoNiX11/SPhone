import hmac
import json
import socket
import threading

from csec_crypto import *

HOST = "127.0.0.1"
PORT = 6000

keyword = "apollo"
base_secret = generate_base_secret(keyword)

seen_ids = set()
SEEN_IDS_MAX = 10000  # Cap to prevent unbounded memory growth


def handle_client(conn, addr):
    print(f"[NEW CONNECTION] {addr}")

    while True:
        try:
            data = conn.recv(4096)
            if not data:
                break

            packet = json.loads(data.decode())

            message_id = packet["id"]

            # --- REPLAY PROTECTION ---
            if message_id in seen_ids:
                print(f"[REPLAY BLOCKED] {addr}")
                continue

            # Cap seen_ids size to prevent unbounded memory growth.
            # In production, replace with a time-based expiry (TTL) store.
            if len(seen_ids) >= SEEN_IDS_MAX:
                seen_ids.clear()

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

                    # --- KEY SEPARATION ---
                    enc_key, mac_key = derive_keys(session_key)

                    expected_mac = generate_hmac(mac_key, iv, ciphertext)

                    if not hmac.compare_digest(expected_mac, received_mac):
                        continue

                    message = decrypt_message(enc_key, iv, ciphertext)
                    break

                except:
                    continue

            if message:
                print(f"[{addr}] {message}")
            else:
                print(f"[{addr}] ❌ Tampered or invalid")

        except Exception as e:
            print(f"[ERROR] {addr}: {e}")
            break

    conn.close()
    print(f"[DISCONNECTED] {addr}")


# --- START SERVER ---
server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
server.bind((HOST, PORT))
server.listen()

print(f"[SERVER RUNNING] {HOST}:{PORT}")

while True:
    conn, addr = server.accept()

    thread = threading.Thread(target=handle_client, args=(conn, addr))
    thread.start()
