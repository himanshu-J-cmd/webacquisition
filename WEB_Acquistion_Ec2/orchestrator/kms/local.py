from typing import Tuple
from orchestrator.kms.base import KMSClient
from cryptography.hazmat.primitives.kdf.pbkdf2 import PBKDF2HMAC
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.backends import default_backend


class LocalKMSClient(KMSClient):
    """Local KMS using PBKDF2 (for development, backward compatible with v2.2)."""

    def __init__(self, encryption_key: str):
        salt = b"crawl4ai_salt_v1"
        kdf = PBKDF2HMAC(
            algorithm=hashes.SHA256(),
            length=32,
            salt=salt,
            iterations=480_000,
            backend=default_backend()
        )
        self._key = kdf.derive(encryption_key.encode())

    async def generate_data_key(self) -> Tuple[bytes, bytes]:
        """Return plaintext key and empty encrypted blob (no envelope for local)."""
        return self._key, b""

    async def decrypt_data_key(self, encrypted_key_blob: bytes) -> bytes:
        """Return the static key (no decryption needed for local)."""
        return self._key

    async def is_healthy(self) -> bool:
        """Local KMS is always healthy."""
        return True
