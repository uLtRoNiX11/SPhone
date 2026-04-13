import hashlib
import hmac
import time

from Crypto.Cipher import AES
from Crypto.Random import get_random_bytes
from Crypto.Util.Padding import pad, unpad


# --- CSEC CORE ---
def generate_base_secret(keyword: str) -> bytes:
    return hashlib.sha256(keyword.encode()).digest()


def get_time_window(interval=8):
    return int(time.time()) // interval


def generate_session_key(base_secret: bytes, window: int) -> bytes:
    message = str(window).encode()
    return hmac.new(base_secret, message, hashlib.sha256).digest()


def generate_hmac(session_key: bytes, iv: bytes, ciphertext: bytes) -> bytes:
    data = iv + ciphertext
    return hmac.new(session_key, data, hashlib.sha256).digest()


# --- AES ENCRYPTION ---
def encrypt_message(session_key: bytes, plaintext: str):
    cipher = AES.new(session_key, AES.MODE_CBC)
    ciphertext = cipher.encrypt(pad(plaintext.encode(), AES.block_size))

    return cipher.iv, ciphertext


# --- AES DECRYPTION ---
def decrypt_message(session_key: bytes, iv: bytes, ciphertext: bytes):
    cipher = AES.new(session_key, AES.MODE_CBC, iv=iv)
    plaintext = unpad(cipher.decrypt(ciphertext), AES.block_size)

    return plaintext.decode()


# --- TEST ---
if __name__ == "__main__":
    keyword = "apollo"

    base_secret = generate_base_secret(keyword)
    window = get_time_window()
    session_key = generate_session_key(base_secret, window)

    message = "Yo, meet me at the usual place"

    iv, encrypted = encrypt_message(session_key, message)
    decrypted = decrypt_message(session_key, iv, encrypted)

    print("Original:", message)
    print("Encrypted:", encrypted.hex())
    print("Decrypted:", decrypted)
