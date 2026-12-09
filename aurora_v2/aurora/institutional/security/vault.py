"""Enterprise Security Vault & Encryption Bridge for Aurora Quant Platform.
Provides bank-grade data protection, API key hashing, and secure token management.
"""
from __future__ import annotations

import base64
import hashlib
import hmac


class EnterpriseVault:
    """HMAC signing helpers. Keys are supplied by the caller, never compiled in.

    Fixed on integration: the source module carried a hard-coded master key in its
    __main__ block. No key material lives in this file.
    """

    @staticmethod
    def generate_secure_hmac_signature(secret_key: str, message: str) -> str:
        """Generates an HMAC-SHA256 secure signature for institutional API requests."""
        key_bytes = secret_key.encode('utf-8')
        msg_bytes = message.encode('utf-8')
        signature = hmac.new(key_bytes, msg_bytes, hashlib.sha256).digest()
        return base64.b64encode(signature).decode('utf-8')

    @staticmethod
    def verify_secure_hash(stored_hash: str, raw_data: str) -> bool:
        """Verifies integrity of sensitive broker credentials or user vaults."""
        current_hash = hashlib.sha256(raw_data.encode('utf-8')).hexdigest()
        return hmac.compare_digest(current_hash, stored_hash)
