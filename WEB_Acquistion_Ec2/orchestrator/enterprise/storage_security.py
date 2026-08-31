import os
import json
from typing import Optional, Dict, Any
from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
from cryptography.hazmat.backends import default_backend
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.kdf.pbkdf2 import PBKDF2HMAC
import secrets
import hashlib
from datetime import datetime, timezone

from shared import logging as slog
from orchestrator.kms.base import KMSClient

logger = slog.get_logger(__name__)


class StorageSecurity:
    """AES-256-GCM encryption at rest with configurable KMS backend."""

    def __init__(
        self,
        kms_client: Optional[KMSClient] = None,
        encryption_key: Optional[str] = None,
        data_residency_zone: str = "unknown",
    ):
        if kms_client is None and encryption_key is None:
            raise ValueError("Either kms_client or encryption_key must be provided")

        # Use provided KMS client, or create local one from encryption_key
        if kms_client:
            self._kms = kms_client
        else:
            from orchestrator.kms.local import LocalKMSClient
            self._kms = LocalKMSClient(encryption_key)

        self._data_residency = data_residency_zone

    @staticmethod
    def _derive_key(password: str, salt: Optional[bytes] = None) -> bytes:
        """Derive AES-256 key from password using PBKDF2 (legacy, for backward compat)."""
        if salt is None:
            salt = b"crawl4ai_salt_v1"

        kdf = PBKDF2HMAC(
            algorithm=hashes.SHA256(),
            length=32,
            salt=salt,
            iterations=480000,
            backend=default_backend(),
        )
        return kdf.derive(password.encode())

    def encrypt_data(self, plaintext: str, key: bytes) -> Dict[str, str]:
        """Encrypt data using AES-256-GCM with provided key."""
        iv = secrets.token_bytes(12)
        cipher = Cipher(
            algorithms.AES(key),
            modes.GCM(iv),
            backend=default_backend(),
        )
        encryptor = cipher.encryptor()
        ciphertext = encryptor.update(plaintext.encode()) + encryptor.finalize()

        return {
            "ciphertext": ciphertext.hex(),
            "iv": iv.hex(),
            "tag": encryptor.tag.hex(),
            "algorithm": "AES-256-GCM",
        }

    def decrypt_data(self, encrypted: Dict[str, str], key: bytes) -> str:
        """Decrypt AES-256-GCM encrypted data with provided key."""
        try:
            ciphertext = bytes.fromhex(encrypted["ciphertext"])
            iv = bytes.fromhex(encrypted["iv"])
            tag = bytes.fromhex(encrypted["tag"])

            cipher = Cipher(
                algorithms.AES(key),
                modes.GCM(iv, tag),
                backend=default_backend(),
            )
            decryptor = cipher.decryptor()
            plaintext = decryptor.update(ciphertext) + decryptor.finalize()

            return plaintext.decode()
        except Exception as e:
            logger.error(f"Decryption failed: {e}")
            raise

    async def encrypt_document(self, doc: Dict[str, Any]) -> Dict[str, Any]:
        """Encrypt entire document with KMS-derived key and envelope."""
        plaintext_key, encrypted_key_blob = await self._kms.generate_data_key()
        plaintext = json.dumps(doc, default=str)
        encrypted = self.encrypt_data(plaintext, plaintext_key)

        return {
            "encrypted_key": encrypted_key_blob.hex() if encrypted_key_blob else "",
            "ciphertext": encrypted["ciphertext"],
            "iv": encrypted["iv"],
            "tag": encrypted["tag"],
            "algorithm": "AES-256-GCM",
            "metadata": {
                "encrypted_at": datetime.now(timezone.utc).isoformat(),
                "data_residency": self._data_residency,
                "kms_backend": self._kms.__class__.__name__,
            },
        }

    async def decrypt_document(self, encrypted_doc: Dict[str, Any]) -> Dict[str, Any]:
        """Decrypt entire document using KMS."""
        encrypted_key_blob = bytes.fromhex(encrypted_doc.get("encrypted_key", "")) if encrypted_doc.get("encrypted_key") else b""
        plaintext_key = await self._kms.decrypt_data_key(encrypted_key_blob)

        encrypted = {
            "ciphertext": encrypted_doc["ciphertext"],
            "iv": encrypted_doc["iv"],
            "tag": encrypted_doc["tag"],
        }
        plaintext = self.decrypt_data(encrypted, plaintext_key)
        return json.loads(plaintext)

    @staticmethod
    def compute_manifest_hash(data: Dict[str, Any]) -> str:
        """Compute SHA-256 manifest hash for exported data."""
        json_str = json.dumps(data, sort_keys=True, default=str)
        return hashlib.sha256(json_str.encode()).hexdigest()

    def secure_delete_file(self, filepath: str, passes: int = 3) -> bool:
        """NIST 800-88 style secure file deletion (overwrite before delete)."""
        try:
            if not os.path.exists(filepath):
                return True

            file_size = os.path.getsize(filepath)

            # Overwrite with random data (NIST recommendation: 3 passes)
            for _ in range(passes):
                with open(filepath, "wb") as f:
                    f.write(secrets.token_bytes(file_size))

            # Delete file
            os.remove(filepath)
            logger.info(f"Securely deleted {filepath} ({passes} overwrite passes)")
            return True

        except Exception as e:
            logger.error(f"Failed to securely delete {filepath}: {e}")
            return False

    def create_encryption_manifest(
        self,
        dataset_id: str,
        files: list,
        schema: Optional[Dict] = None,
    ) -> Dict[str, Any]:
        """Create manifest for encrypted dataset export."""
        manifest = {
            "dataset_id": dataset_id,
            "created_at": datetime.now(timezone.utc).isoformat(),
            "encryption_algorithm": "AES-256-GCM",
            "kms_backend": self._kms.__class__.__name__,
            "data_residency": self._data_residency,
            "file_count": len(files),
            "files": [
                {
                    "name": f,
                    "sha256": "computed_on_export",  # Compute at export time
                }
                for f in files
            ],
            "schema": schema,
        }

        # Compute manifest hash
        manifest["manifest_hash"] = self.compute_manifest_hash(manifest)
        return manifest

    async def set_data_ttl(
        self,
        dataset_id: str,
        ttl_days: int,
        redis_client,
    ) -> None:
        """Set TTL on encrypted dataset for automatic expiry."""
        expiry_timestamp = datetime.now(timezone.utc).timestamp() + (ttl_days * 86400)
        await redis_client.set(
            f"data_ttl:{dataset_id}",
            str(expiry_timestamp),
            ex=ttl_days * 86400,
        )
        logger.info(f"Set {ttl_days}-day TTL on dataset {dataset_id}")

    async def check_data_expiry(
        self,
        dataset_id: str,
        redis_client,
    ) -> bool:
        """Check if dataset has expired."""
        expiry = await redis_client.get(f"data_ttl:{dataset_id}")
        if not expiry:
            return False

        if isinstance(expiry, bytes):
            expiry = expiry.decode()

        expiry_timestamp = float(expiry)
        now = datetime.now(timezone.utc).timestamp()

        return now > expiry_timestamp
