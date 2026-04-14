import json
import socket
import threading

ATTACKER_HOST = "127.0.0.1"
ATTACKER_PORT = 5000

SERVER_HOST = "127.0.0.1"
SERVER_PORT = 6000

tamper_lock = threading.Lock()


def relay_client_to_server(client_conn, server_conn, client_addr):
    """Intercepts packets from client → server. Allows tampering."""
    while True:
        data = client_conn.recv(4096)
        if not data:
            break

        print(f"\n[ATTACKER] Packet from client {client_addr}")

        try:
            packet = json.loads(data.decode())
        except:
            print("[ATTACKER] Invalid packet, forwarding...")
            server_conn.send(data)
            continue

        with tamper_lock:
            choice = input("Tamper? (y/n): ")

            if choice.lower() == "y":
                tamper_type = input("1 = ciphertext, 2 = mac: ")

                if tamper_type == "1":
                    ct = bytearray(bytes.fromhex(packet["ciphertext"]))
                    ct[0] ^= 1
                    packet["ciphertext"] = ct.hex()
                    print("[ATTACKER] Ciphertext modified!")

                elif tamper_type == "2":
                    mac = bytearray(bytes.fromhex(packet["mac"]))
                    mac[0] ^= 1
                    packet["mac"] = mac.hex()
                    print("[ATTACKER] MAC modified!")

        server_conn.send(json.dumps(packet).encode())

    server_conn.close()


def relay_server_to_client(client_conn, server_conn, client_addr):
    """Intercepts packets from server → client. Allows tampering."""
    while True:
        data = server_conn.recv(4096)
        if not data:
            break

        print(f"\n[ATTACKER] Packet from server → client {client_addr}")

        try:
            packet = json.loads(data.decode())
        except:
            print("[ATTACKER] Invalid packet, forwarding...")
            client_conn.send(data)
            continue

        with tamper_lock:
            choice = input("Tamper? (y/n): ")

            if choice.lower() == "y":
                tamper_type = input("1 = ciphertext, 2 = mac: ")

                if tamper_type == "1":
                    ct = bytearray(bytes.fromhex(packet["ciphertext"]))
                    ct[0] ^= 1
                    packet["ciphertext"] = ct.hex()
                    print("[ATTACKER] Ciphertext modified!")

                elif tamper_type == "2":
                    mac = bytearray(bytes.fromhex(packet["mac"]))
                    mac[0] ^= 1
                    packet["mac"] = mac.hex()
                    print("[ATTACKER] MAC modified!")

        client_conn.send(json.dumps(packet).encode())

    client_conn.close()


def handle_client(client_conn, client_addr):
    print(f"[INTERCEPTED] {client_addr}")

    # Connect to real server
    server_conn = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    server_conn.connect((SERVER_HOST, SERVER_PORT))

    # Two threads: one for each direction
    t1 = threading.Thread(
        target=relay_client_to_server,
        args=(client_conn, server_conn, client_addr),
        daemon=True
    )
    t2 = threading.Thread(
        target=relay_server_to_client,
        args=(client_conn, server_conn, client_addr),
        daemon=True
    )

    t1.start()
    t2.start()

    t1.join()
    t2.join()

    print(f"[DISCONNECTED] {client_addr}")


# --- START ATTACKER SERVER ---
attacker = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
attacker.bind((ATTACKER_HOST, ATTACKER_PORT))
attacker.listen()

print("[ATTACKER RUNNING] Listening for connections...\n")

while True:
    client_conn, client_addr = attacker.accept()
    thread = threading.Thread(target=handle_client, args=(client_conn, client_addr))
    thread.start()
