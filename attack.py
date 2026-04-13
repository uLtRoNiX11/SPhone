import json
import socket

ATTACKER_HOST = "127.0.0.1"
ATTACKER_PORT = 5000

SERVER_HOST = "127.0.0.1"
SERVER_PORT = 6000

# --- SETUP ---
attacker = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
attacker.bind((ATTACKER_HOST, ATTACKER_PORT))
attacker.listen(1)

print("Attacker listening...")

client_conn, client_addr = attacker.accept()
print(f"Intercepted client: {client_addr}")

server_conn = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
server_conn.connect((SERVER_HOST, SERVER_PORT))

# --- MAIN LOOP ---
while True:
    data = client_conn.recv(4096)

    if not data:
        break

    print("\n[ATTACKER] Intercepted packet")

    try:
        packet = json.loads(data.decode())
    except:
        print("[ATTACKER] Invalid packet format, forwarding unchanged.")
        server_conn.send(data)
        continue

    choice = input("Tamper packet? (y/n): ")

    if choice.lower() == "y":
        tamper_type = input("Tamper (1) ciphertext or (2) mac?: ")

        if tamper_type == "1":
            # --- TAMPER CIPHERTEXT ---
            ct = bytearray(bytes.fromhex(packet["ciphertext"]))
            ct[0] ^= 1  # flip a bit
            packet["ciphertext"] = ct.hex()
            print("[ATTACKER] Ciphertext modified!")

        elif tamper_type == "2":
            # --- TAMPER MAC ---
            mac = bytearray(bytes.fromhex(packet["mac"]))
            mac[0] ^= 1  # flip a bit
            packet["mac"] = mac.hex()
            print("[ATTACKER] MAC modified!")

        else:
            print("[ATTACKER] Invalid option, no tampering.")

    # --- FORWARD MODIFIED PACKET ---
    new_data = json.dumps(packet).encode()
    server_conn.send(new_data)

# --- CLEANUP ---
client_conn.close()
server_conn.close()
