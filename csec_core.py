import hashlib
import hmac
import time


# --- STEP 1: Generate base secret from keyword ---
def generate_base_secret(keyword: str) -> bytes:
    return hashlib.sha256(keyword.encode()).digest()


# --- STEP 2: Get current time window ---
def get_time_window(interval=6):
    return int(time.time()) // interval


# --- STEP 3: Generate session key using HMAC ---
def generate_session_key(base_secret: bytes, window: int) -> bytes:
    message = str(window).encode()
    return hmac.new(base_secret, message, hashlib.sha256).digest()


# --- TEST RUN ---
if __name__ == "__main__":
    keyword = "apollo"

    base_secret = generate_base_secret(keyword)
    window = get_time_window()

    session_key = generate_session_key(base_secret, window)

    print("Time window:", window)
    print("Session key (hex):", session_key.hex())
