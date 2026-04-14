import hmac as hmac_lib
import json
import socket
import threading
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


# --- RECEIVE THREAD ---
# Listens for incoming messages from the server and decrypts them
def receive_loop():
    while True:
        try:
            data = client.recv(4096)
            if not data:
                print("\n[DISCONNECTED] Server closed the connection.")
                break

            packet = json.loads(data.decode())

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
                print(f"\n{message}")
                print("You: ", end="", flush=True)
            else:
                print("\n[❌ Tampered or invalid message received]")

        except Exception as e:
            print(f"[ERROR] {e}")
            break


# --- SEND LOOP ---
# Reads input and sends encrypted messages to the server
def send_loop():
    while True:
        try:
            msg = input("You: ")

            full_message = f"{username}: {msg}"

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

            client.send(json.dumps(packet).encode())

        except Exception as e:
            print(f"[ERROR] {e}")
            break

    client.close()


# --- START THREADS ---
recv_thread = threading.Thread(target=receive_loop, daemon=True)
recv_thread.start()

send_loop()
