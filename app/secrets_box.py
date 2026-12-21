"""দোকানের WhatsApp access token DB-তে এনক্রিপ্ট করে রাখা।

আলাদা লাইব্রেরি ছাড়া stdlib দিয়েই authenticated encryption:
HMAC-SHA256 keystream (CTR-ধাঁচের) + encrypt-then-MAC। চাবি আসে
TOKEN_ENCRYPTION_KEY env থেকে — Render-এ লম্বা random মান বসাতে হবে।
env না থাকলে VERIFY_TOKEN থেকে চাবি বানানো হয় (শুধু obfuscation,
আসল সুরক্ষার জন্য TOKEN_ENCRYPTION_KEY বসানো জরুরি)। চাবি বদলালে
আগের token আর পড়া যাবে না — তখন ড্যাশবোর্ডে আবার বসাতে হবে।
ফরম্যাট: v1:<base64 nonce+ciphertext+tag>
"""
import base64
import hashlib
import hmac
import os
import secrets

_PREFIX = "v1:"


def _key() -> bytes:
    raw = os.getenv("TOKEN_ENCRYPTION_KEY", "").strip()
    if not raw:
        from app.config import settings
        raw = "fallback:" + settings.VERIFY_TOKEN
    return hashlib.sha256(("wa-token:" + raw).encode()).digest()


def _keystream(key: bytes, nonce: bytes, length: int) -> bytes:
    out, counter = b"", 0
    while len(out) < length:
        out += hmac.new(key, nonce + counter.to_bytes(4, "big"),
                        hashlib.sha256).digest()
        counter += 1
    return out[:length]


def encrypt_secret(plain: str) -> str:
    plain = (plain or "").strip()
    if not plain:
        return ""
    key, nonce = _key(), secrets.token_bytes(16)
    data = plain.encode()
    cipher = bytes(a ^ b for a, b in zip(data, _keystream(key, nonce, len(data))))
    tag = hmac.new(key, b"tag" + nonce + cipher, hashlib.sha256).digest()[:16]
    return _PREFIX + base64.urlsafe_b64encode(nonce + cipher + tag).decode()


def decrypt_secret(stored: str) -> str:
    stored = (stored or "").strip()
    if not stored:
        return ""
    if not stored.startswith(_PREFIX):
        return stored  # পুরনো plain মান থাকলে যেমন আছে
    try:
        blob = base64.urlsafe_b64decode(stored[len(_PREFIX):].encode())
        nonce, cipher, tag = blob[:16], blob[16:-16], blob[-16:]
        key = _key()
        expect = hmac.new(key, b"tag" + nonce + cipher,
                          hashlib.sha256).digest()[:16]
        if not hmac.compare_digest(tag, expect):
            return ""  # চাবি বদলেছে/নষ্ট — ভুল token ব্যবহার হবে না
        plain = bytes(a ^ b for a, b in
                      zip(cipher, _keystream(key, nonce, len(cipher))))
        return plain.decode()
    except Exception:
        return ""
