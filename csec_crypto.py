import hashlib
import hmac
import time

from Crypto.Cipher import AES
from Crypto.Random import get_random_bytes
from Crypto.Util.Padding import pad, unpad


# --- CSEC CORE ---
def generate_base_secret(keyword: str) -> bytes:
    return hashlib.sha256(keyword.encode()).digest()


def get_time_window(interval=600):  # 600 seconds = 10 minutes (use 8 for testing)
    return int(time.time()) // interval


def generate_session_key(base_secret: bytes, window: int) -> bytes:
    message = str(window).encode()
    return hmac.new(base_secret, message, hashlib.sha256).digest()


# --- KEY SEPARATION ---
# Using the same key for both encryption and MAC is a known cryptographic weakness.
# We derive two separate keys from the session key — one for AES, one for HMAC.
def derive_keys(session_key: bytes) -> tuple[bytes, bytes]:
    enc_key = hmac.new(session_key, b"encryption", hashlib.sha256).digest()
    mac_key = hmac.new(session_key, b"authentication", hashlib.sha256).digest()
    return enc_key, mac_key


def generate_hmac(mac_key: bytes, iv: bytes, ciphertext: bytes) -> bytes:
    data = iv + ciphertext
    return hmac.new(mac_key, data, hashlib.sha256).digest()


# --- AES ENCRYPTION ---
def encrypt_message(enc_key: bytes, plaintext: str):
    cipher = AES.new(enc_key, AES.MODE_CBC)
    ciphertext = cipher.encrypt(pad(plaintext.encode(), AES.block_size))
    return cipher.iv, ciphertext


# --- AES DECRYPTION ---
def decrypt_message(enc_key: bytes, iv: bytes, ciphertext: bytes):
    cipher = AES.new(enc_key, AES.MODE_CBC, iv=iv)
    plaintext = unpad(cipher.decrypt(ciphertext), AES.block_size)
    return plaintext.decode()


# --- TEST ---
if __name__ == "__main__":
    keyword = "apollo"

    base_secret = generate_base_secret(keyword)
    window = get_time_window()
    session_key = generate_session_key(base_secret, window)

    enc_key, mac_key = derive_keys(session_key)

    message = "Yo, meet me at the usual place"

    iv, encrypted = encrypt_message(enc_key, message)
    mac = generate_hmac(mac_key, iv, encrypted)
    decrypted = decrypt_message(enc_key, iv, encrypted)

    print("Original  :", message)
    print("Encrypted :", encrypted.hex())
    print("MAC       :", mac.hex())
    print("Decrypted :", decrypted)
