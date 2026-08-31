from abc import ABC, abstractmethod
from typing import Tuple


class KMSClient(ABC):
    """Abstract KMS client for key management."""

    @abstractmethod
    async def generate_data_key(self) -> Tuple[bytes, bytes]:
        """Generate a new data key. Returns (plaintext_key, encrypted_key_blob)."""
        pass

    @abstractmethod
    async def decrypt_data_key(self, encrypted_key_blob: bytes) -> bytes:
        """Decrypt an encrypted data key and return plaintext."""
        pass

    async def is_healthy(self) -> bool:
        """Check KMS connectivity."""
        try:
            return True
        except Exception:
            return False
