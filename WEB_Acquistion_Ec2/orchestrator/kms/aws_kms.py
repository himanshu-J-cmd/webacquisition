import asyncio
from typing import Tuple
from orchestrator.kms.base import KMSClient


class AWSKMSClient(KMSClient):
    """AWS KMS client using boto3 for envelope encryption."""

    def __init__(self, key_id: str, region: str = "us-east-1"):
        self._key_id = key_id
        self._region = region
        try:
            import boto3
            self._client = boto3.client("kms", region_name=region)
        except ImportError:
            raise ImportError("boto3 is required for AWSKMSClient. Install with: pip install boto3")

    async def generate_data_key(self) -> Tuple[bytes, bytes]:
        """Generate a new data key using AWS KMS."""
        try:
            resp = await asyncio.to_thread(
                self._client.generate_data_key,
                KeyId=self._key_id,
                KeySpec="AES_256"
            )
            return resp["Plaintext"], resp["CiphertextBlob"]
        except Exception as e:
            raise RuntimeError(f"Failed to generate data key: {e}")

    async def decrypt_data_key(self, encrypted_key_blob: bytes) -> bytes:
        """Decrypt an encrypted data key using AWS KMS."""
        try:
            resp = await asyncio.to_thread(
                self._client.decrypt,
                CiphertextBlob=encrypted_key_blob
            )
            return resp["Plaintext"]
        except Exception as e:
            raise RuntimeError(f"Failed to decrypt data key: {e}")

    async def is_healthy(self) -> bool:
        """Check AWS KMS connectivity."""
        try:
            await asyncio.to_thread(
                self._client.describe_key,
                KeyId=self._key_id
            )
            return True
        except Exception:
            return False
