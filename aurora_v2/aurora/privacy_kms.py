"""KMS-ready Envelope Encryption with key_id versioning and key rotation."""
from __future__ import annotations

import base64
import hashlib
import hmac
import os
from typing import Dict, Optional, Protocol


class KeyProvider(Protocol):
    def active_key_id(self) -> str: ...
    def get_key(self, key_id: str) -> bytes: ...


class EnvKeyProvider:
    """In-memory / environment-backed key ring supporting rotation."""

    def __init__(self, keys: Optional[Dict[str, bytes]] = None, active_id: str = "k1") -> None:
        self._keys: Dict[str, bytes] = dict(keys or {})
        if not self._keys:
            raw = os.environ.get("AURORA_MASTER_KEY", "aurora-dev-master-key-change-in-prod").encode("utf-8")
            self._keys[active_id] = hashlib.sha256(raw).digest()
        self._active_id = active_id

    def active_key_id(self) -> str:
        return self._active_id

    def get_key(self, key_id: str) -> bytes:
        if key_id not in self._keys:
            raise KeyError(f"unknown key_id: {key_id}")
        return self._keys[key_id]

    def rotate(self, new_key_id: str, new_key: Optional[bytes] = None) -> str:
        self._keys[new_key_id] = new_key or os.urandom(32)
        self._active_id = new_key_id
        return new_key_id


def envelope_encrypt(plaintext: str, provider: KeyProvider) -> str:
    key_id = provider.active_key_id()
    master = provider.get_key(key_id)
    enc_key = hashlib.sha256(b"env-enc|" + master).digest()
    mac_key = hashlib.sha256(b"env-mac|" + master).digest()
    nonce = os.urandom(16)
    data = plaintext.encode("utf-8")
    out = bytearray(len(data))
    for i in range(0, len(data), 32):
        block = hashlib.sha256(enc_key + nonce + (i // 32).to_bytes(4, "big")).digest()
        chunk = data[i:i + 32]
        for j, b in enumerate(chunk):
            out[i + j] = b ^ block[j]
    tag = hmac.new(mac_key, key_id.encode("utf-8") + b"|" + nonce + bytes(out), hashlib.sha256).digest()
    b64 = base64.urlsafe_b64encode(nonce + tag + bytes(out)).decode("ascii")
    return f"enc:v2:{key_id}:{b64}"


def envelope_decrypt(token: str, provider: KeyProvider) -> str:
    if not token.startswith("enc:v2:"):
        from aurora.privacy import decrypt_at_rest
        return decrypt_at_rest(token)
    parts = token.split(":", 3)
    if len(parts) != 4:
        raise ValueError("malformed v2 envelope token")
    _, _, key_id, b64 = parts
    raw = base64.urlsafe_b64decode(b64.encode("ascii"))
    if len(raw) < 48:
        raise ValueError("corrupted v2 envelope payload")
    nonce, tag, ct = raw[:16], raw[16:48], raw[48:]
    master = provider.get_key(key_id)
    enc_key = hashlib.sha256(b"env-enc|" + master).digest()
    mac_key = hashlib.sha256(b"env-mac|" + master).digest()
    expected = hmac.new(mac_key, key_id.encode("utf-8") + b"|" + nonce + ct, hashlib.sha256).digest()
    if not hmac.compare_digest(tag, expected):
        raise ValueError("tampered v2 envelope payload")
    out = bytearray(len(ct))
    for i in range(0, len(ct), 32):
        block = hashlib.sha256(enc_key + nonce + (i // 32).to_bytes(4, "big")).digest()
        chunk = ct[i:i + 32]
        for j, b in enumerate(chunk):
            out[i + j] = b ^ block[j]
    return bytes(out).decode("utf-8")
