import httpx
import hmac
import hashlib
import json
import asyncio
import uuid
from datetime import datetime, timezone
from typing import Optional
from logging import Logger


class WebhookHandler:
    """Handle webhook delivery with HMAC signing, retries, and DLQ tracking."""

    def __init__(
        self,
        logger: Logger,
        max_retries: int = 5,
        timeout_seconds: int = 30,
        backoff_base_ms: int = 1000,
    ):
        self.logger = logger
        self.max_retries = max_retries
        self.timeout_seconds = timeout_seconds
        self.backoff_base_ms = backoff_base_ms

    async def call_webhook(
        self,
        job_id: str,
        webhook_url: str,
        webhook_secret: Optional[str],
        payload: dict,
        dlq_callback=None,
    ) -> bool:
        """
        POST webhook with HMAC signature and exponential backoff retries.

        Args:
            job_id: Unique job identifier
            webhook_url: URL to POST to
            webhook_secret: Secret for HMAC signing (optional)
            payload: JSON payload to send
            dlq_callback: Async callback to record failures in DLQ

        Returns:
            True if successful (2xx response), False if all retries exhausted
        """
        event_id = payload.get("event_id") or str(uuid.uuid4())
        payload["event_id"] = event_id
        payload_bytes = json.dumps(payload, separators=(',', ':')).encode('utf-8')
        headers = await self._build_headers(payload_bytes, webhook_secret, event_id=event_id)

        for attempt in range(self.max_retries):
            try:
                async with httpx.AsyncClient() as client:
                    response = await client.post(
                        webhook_url,
                        content=payload_bytes,
                        headers=headers,
                        timeout=self.timeout_seconds,
                    )

                    if 200 <= response.status_code < 300:
                        self.logger.info(
                            f"Webhook succeeded for {job_id} (attempt {attempt + 1})"
                        )
                        return True
                    else:
                        self.logger.warning(
                            f"Webhook returned {response.status_code} for {job_id} (attempt {attempt + 1})"
                        )

            except httpx.TimeoutException:
                self.logger.warning(
                    f"Webhook timeout for {job_id} (attempt {attempt + 1})"
                )
            except httpx.RequestError as e:
                self.logger.warning(
                    f"Webhook request error for {job_id}: {e} (attempt {attempt + 1})"
                )
            except Exception as e:
                self.logger.warning(
                    f"Webhook error for {job_id}: {e} (attempt {attempt + 1})"
                )

            # Exponential backoff: 1s, 2s, 4s, 8s, 16s
            if attempt < self.max_retries - 1:
                wait_time = (2 ** attempt) * (self.backoff_base_ms / 1000)
                await asyncio.sleep(wait_time)

        # All retries exhausted
        self.logger.error(
            f"Webhook failed after {self.max_retries} retries for {job_id}"
        )

        # Record in DLQ
        if dlq_callback:
            await dlq_callback(job_id, self.max_retries, "Max retries exhausted")

        return False

    async def _build_headers(
        self,
        payload_bytes: bytes | dict,
        webhook_secret: Optional[str],
        event_id: Optional[str] = None,
    ) -> dict:
        """Build headers with replay-resistant HMAC-SHA256 signature if secret provided."""
        event_id = event_id or str(uuid.uuid4())
        if isinstance(payload_bytes, dict):
            payload_bytes = json.dumps(payload_bytes, separators=(',', ':')).encode('utf-8')
        timestamp = datetime.now(timezone.utc).isoformat()
        body_hash = hashlib.sha256(payload_bytes).hexdigest()
        headers = {
            "Content-Type": "application/json",
            "X-Crawl-Timestamp": timestamp,
            "X-Crawl-Event-Id": event_id,
            "X-Crawl-Body-SHA256": body_hash,
        }

        if webhook_secret:
            signing_base = f"{timestamp}.{event_id}.{body_hash}".encode()
            signature = hmac.new(
                webhook_secret.encode(),
                signing_base,
                hashlib.sha256,
            ).hexdigest()
            headers["X-Crawl-Signature"] = f"v1={signature}"

        return headers

    async def dispatch_webhook(
        self,
        redis_client,
        job_id: str,
        webhook_url: str,
        webhook_secret: Optional[str],
        payload: dict,
    ) -> str:
        """Persist webhook state and deliver asynchronously."""
        event_id = payload.get("event_id") or str(uuid.uuid4())
        payload["event_id"] = event_id
        record_key = f"webhook:event:{event_id}"
        record = {
            "event_id": event_id,
            "job_id": job_id,
            "webhook_url": webhook_url,
            "payload": payload,
            "status": "queued",
            "created_at": datetime.now(timezone.utc).isoformat(),
        }
        await redis_client.set(record_key, json.dumps(record, default=str), ex=86400 * 7)
        await redis_client.lpush("webhook:queue", event_id)

        async def dlq_callback(failed_job_id: str, attempts: int, reason: str):
            record["status"] = "dead_letter"
            record["attempts"] = attempts
            record["reason"] = reason
            record["updated_at"] = datetime.now(timezone.utc).isoformat()
            await redis_client.set(record_key, json.dumps(record, default=str), ex=86400 * 30)
            await redis_client.lpush("webhook:dlq", event_id)

        async def deliver():
            record["status"] = "delivering"
            record["updated_at"] = datetime.now(timezone.utc).isoformat()
            await redis_client.set(record_key, json.dumps(record, default=str), ex=86400 * 7)
            ok = await self.call_webhook(
                job_id=job_id,
                webhook_url=webhook_url,
                webhook_secret=webhook_secret,
                payload=payload,
                dlq_callback=dlq_callback,
            )
            if ok:
                record["status"] = "delivered"
                record["updated_at"] = datetime.now(timezone.utc).isoformat()
                await redis_client.set(record_key, json.dumps(record, default=str), ex=86400 * 30)

        asyncio.create_task(deliver())
        return event_id

    @staticmethod
    def verify_signature(
        request_body: str,
        signature_header: str,
        webhook_secret: str,
        timestamp: Optional[str] = None,
        event_id: Optional[str] = None,
        body_sha256: Optional[str] = None,
    ) -> bool:
        """
        Verify webhook signature on client side.

        Args:
            request_body: Raw request body as string
            signature_header: X-Crawl-Signature header value
            webhook_secret: Secret used to sign

        Returns:
            True if signature matches, False otherwise
        """
        if not signature_header.startswith("v1="):
            return False

        if timestamp and event_id and body_sha256:
            actual_body_hash = hashlib.sha256(request_body.encode()).hexdigest()
            if not hmac.compare_digest(actual_body_hash, body_sha256):
                return False
            signing_base = f"{timestamp}.{event_id}.{body_sha256}".encode()
        else:
            signing_base = request_body.encode()

        expected_signature = hmac.new(webhook_secret.encode(), signing_base, hashlib.sha256).hexdigest()

        provided_signature = signature_header[3:]  # Remove "v1=" prefix

        return hmac.compare_digest(provided_signature, expected_signature)
