import json
import socket
import time

from csec_crypto import *

HOST = "127.0.0.1"
PORT = 5000

keyword = "apollo"

base_secret = generate_base_secret(keyword)

client = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
client.connect((HOST, PORT))

while True:
    message = input("You: ")

    window = get_time_window()
    session_key = generate_session_key(base_secret, window)

    iv, encrypted = encrypt_message(session_key, message)

    message_id = str(time.time())

    mac = generate_hmac(session_key, iv, encrypted)

    packet = {
        "id": message_id,
        "iv": iv.hex(),
        "ciphertext": encrypted.hex(),
        "mac": mac.hex(),
    }

    client.send(json.dumps(packet).encode())

client.close()
