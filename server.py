import hmac as hmac_lib
import json
import socket
import threading
import time

from csec_crypto import *

HOST = "127.0.0.1"
PORT = 6000

keyword = "apollo"
base_secret = generate_base_secret(keyword)

seen_ids = set()
seen_ids_lock = threading.Lock()
SEEN_IDS_MAX = 10000  # Cap to prevent unbounded memory growth

server_username = "Server"


# --- RECEIVE THREAD ---
# Handles incoming encrypted messages from a connected client
def receive_loop(conn, addr):
    while True:
        try:
            data = conn.recv(4096)
            if not data:
                break

            packet = json.loads(data.decode())

            message_id = packet["id"]

            # --- REPLAY PROTECTION ---
            with seen_ids_lock:
                if message_id in seen_ids:
                    print(f"[REPLAY BLOCKED] {addr}")
                    continue

                # Cap size to prevent unbounded memory growth.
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
                    enc_key, mac_key = derive_keys(session_key)

                    expected_mac = generate_hmac(mac_key, iv, ciphertext)

                    if not hmac_lib.compare_digest(expected_mac, received_mac):
                        continue

                    message = decrypt_message(enc_key, iv, ciphertext)
                    break

                except:
                    continue

            if message:
                print(f"\n[{addr}] {message}")
                print("You: ", end="", flush=True)
            else:
                print(f"\n[{addr}] ❌ Tampered or invalid")

        except Exception as e:
            print(f"[ERROR] {addr}: {e}")
            break

    conn.close()
    print(f"[DISCONNECTED] {addr}")


# --- SEND LOOP ---
# Reads server input and sends encrypted messages to a connected client
def send_loop(conn):
    while True:
        try:
            msg = input("You: ")

            full_message = f"{server_username}: {msg}"

            window = get_time_window()
            session_key = generate_session_key(base_secret, window)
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

            conn.send(json.dumps(packet).encode())

        except Exception as e:
            print(f"[ERROR] {e}")
            break


def handle_client(conn, addr):
    print(f"[NEW CONNECTION] {addr}")

    recv_thread = threading.Thread(target=receive_loop, args=(conn, addr), daemon=True)
    recv_thread.start()

    send_loop(conn)


# --- START SERVER ---
server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
server.bind((HOST, PORT))
server.listen()

print(f"[SERVER RUNNING] {HOST}:{PORT}\n")

while True:
    conn, addr = server.accept()
    thread = threading.Thread(target=handle_client, args=(conn, addr))
    thread.start()
