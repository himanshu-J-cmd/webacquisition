import json
import hashlib
import hmac
from pathlib import Path
from datetime import datetime, timezone
from typing import Optional, Dict, Any, List, TYPE_CHECKING

import redis.asyncio as aioredis

from shared import logging as slog

if TYPE_CHECKING:
    from orchestrator.cache import CacheBackend

logger = slog.get_logger(__name__)


class AuditLogger:
    """Immutable, HMAC-chained audit logger for compliance and forensics.

    Entry bodies live under L1 ``audit/``. Redis holds only sequence, prior-hash,
    and tiny seq indexes. Every Redis audit key and every L1 audit object uses the
    same ``retention_days`` TTL (refreshed on each write).
    """

    def __init__(
        self,
        redis_client: aioredis.Redis,
        hmac_secret: str,
        durable_store: "CacheBackend",
        siem_endpoint: Optional[str] = None,
        retention_days: int = 90,
    ):
        self._redis = redis_client
        self._hmac_secret = hmac_secret.encode()
        self._siem_endpoint = siem_endpoint
        self._retention_days = retention_days
        self._durable = durable_store

    def _ttl_seconds(self) -> int:
        return self._retention_days * 86400

    async def _touch_index(self, index_key: str, seq_num: int) -> None:
        """Push seq and refresh index TTL to match L1 retention."""
        await self._redis.lpush(index_key, seq_num)
        await self._redis.expire(index_key, self._ttl_seconds())

    async def _commit_chain_tip(self, prior_hash_key: str, entry_hash: str) -> None:
        """Persist chain tip and refresh TTL on sequence + prior-hash."""
        ttl = self._ttl_seconds()
        await self._redis.set(prior_hash_key, entry_hash, ex=ttl)
        await self._redis.expire("audit:sequence", ttl)

    def _compute_entry_hash(self, entry: Dict[str, Any], prior_hash: str = "") -> str:
        """Compute HMAC-SHA256 hash of entry with prior hash for chaining."""
        entry_json = json.dumps(entry, sort_keys=True, default=str)
        message = (prior_hash + entry_json).encode()
        return hmac.new(self._hmac_secret, message, hashlib.sha256).hexdigest()

    def _entry_durable_key(self, seq_num: int | str) -> str:
        return f"audit/entry/{seq_num}.json"

    def _policy_durable_key(self, job_id: str, url_hash: str) -> str:
        return f"audit/policy/{job_id}/{url_hash}.json"

    def _pii_durable_key(self, job_id: str) -> str:
        return f"audit/pii/{job_id}.json"

    def _export_failure_durable_key(self, sequence: Any) -> str:
        return f"audit/export_failure/{sequence}.json"

    async def _persist_entry_body(self, seq_num: int, entry: Dict[str, Any]) -> None:
        payload = json.dumps(entry, default=str).encode()
        await self._durable.set(self._entry_durable_key(seq_num), payload, ttl=self._ttl_seconds())

    async def _persist_aux(self, durable_key: str, entry: Dict[str, Any]) -> None:
        payload = json.dumps(entry, default=str).encode()
        await self._durable.set(durable_key, payload, ttl=self._ttl_seconds())

    async def log_crawl_job(
        self,
        job_id: str,
        user_id: str,
        username: str,
        target_url: str,
        config_hash: str,
        extracted_schema: Optional[Dict] = None,
        data_volume_bytes: int = 0,
        pii_detection_count: int = 0,
        policy_decisions: Optional[Dict] = None,
        exit_status: str = "pending",
        page_number: int = 1,
    ) -> str:
        """Log a crawl job page with global sequence ordering and HMAC chaining."""
        timestamp = datetime.now(timezone.utc).isoformat()

        seq_num = await self._redis.incr("audit:sequence")

        prior_hash_key = "audit:prior_hash:global"
        prior_hash = (await self._redis.get(prior_hash_key)) or ""
        if isinstance(prior_hash, bytes):
            prior_hash = prior_hash.decode()

        entry = {
            "sequence": seq_num,
            "timestamp": timestamp,
            "event_type": "crawl_job",
            "job_id": job_id,
            "page_number": page_number,
            "user_id": user_id,
            "username": username,
            "target_url": target_url,
            "config_hash": config_hash,
            "extracted_schema": extracted_schema,
            "data_volume_bytes": data_volume_bytes,
            "pii_detection_count": pii_detection_count,
            "policy_decisions": policy_decisions or {},
            "exit_status": exit_status,
        }

        entry_hash = self._compute_entry_hash(entry, prior_hash)
        entry["entry_hash"] = entry_hash
        entry["prior_hash"] = prior_hash

        await self._persist_entry_body(seq_num, entry)

        # Tiny Redis indexes (seq numbers only); TTL matches L1 retention.
        await self._touch_index(f"audit:index:job:{job_id}", seq_num)
        await self._touch_index(f"audit:index:user:{user_id}", seq_num)

        await self._commit_chain_tip(prior_hash_key, entry_hash)

        if self._siem_endpoint:
            await self._send_to_siem(entry)

        logger.info(f"Audit logged crawl job {job_id} page {page_number} (seq {seq_num}) for {username}")
        return entry_hash

    async def log_user_action(
        self,
        action: str,
        user_id: str,
        username: str,
        resource: str,
        details: Optional[Dict] = None,
        result: str = "success",
    ) -> str:
        """Log user management or admin actions using global sequence ordering."""
        timestamp = datetime.now(timezone.utc).isoformat()

        seq_num = await self._redis.incr("audit:sequence")

        prior_hash_key = "audit:prior_hash:global"
        prior_hash = (await self._redis.get(prior_hash_key)) or ""
        if isinstance(prior_hash, bytes):
            prior_hash = prior_hash.decode()

        entry = {
            "sequence": seq_num,
            "timestamp": timestamp,
            "event_type": "admin_action",
            "action": action,
            "user_id": user_id,
            "username": username,
            "resource": resource,
            "details": details or {},
            "result": result,
        }

        entry_hash = self._compute_entry_hash(entry, prior_hash)
        entry["entry_hash"] = entry_hash
        entry["prior_hash"] = prior_hash

        await self._persist_entry_body(seq_num, entry)

        await self._touch_index(f"audit:index:user:{user_id}", seq_num)

        await self._commit_chain_tip(prior_hash_key, entry_hash)

        if self._siem_endpoint:
            await self._send_to_siem(entry)

        logger.info(f"Audit logged admin action: {action} on {resource} by {username} (seq {seq_num})")
        return entry_hash

    async def log_policy_decision(
        self,
        job_id: str,
        target_url: str,
        decision: str,
        reason: str,
        allowed_by: str,
    ) -> None:
        """Log policy enforcement decision (allowlist, robots.txt, etc)."""
        timestamp = datetime.now(timezone.utc).isoformat()
        url_hash = hashlib.md5(target_url.encode()).hexdigest()

        entry = {
            "timestamp": timestamp,
            "event_type": "policy_decision",
            "job_id": job_id,
            "target_url": target_url,
            "decision": decision,
            "reason": reason,
            "allowed_by": allowed_by,
        }

        await self._persist_aux(self._policy_durable_key(job_id, url_hash), entry)

    async def log_pii_detection(
        self,
        job_id: str,
        detected_entities: Dict[str, int],
        action_taken: str,
        gdpr_flag_raised: bool,
    ) -> None:
        """Log PII detection and handling."""
        timestamp = datetime.now(timezone.utc).isoformat()

        entry = {
            "timestamp": timestamp,
            "event_type": "pii_detection",
            "job_id": job_id,
            "detected_entities": detected_entities,
            "action_taken": action_taken,
            "gdpr_flag_raised": gdpr_flag_raised,
        }

        await self._persist_aux(self._pii_durable_key(job_id), entry)

    async def get_audit_record(self, record_key: str) -> Optional[Dict]:
        """Retrieve an audit entry body from the durable store."""
        if not record_key.startswith("audit:entry:"):
            return None
        seq = record_key.rsplit(":", 1)[-1]
        data = await self._durable.get(self._entry_durable_key(seq))
        if not data:
            return None
        if isinstance(data, bytes):
            data = data.decode()
        return json.loads(data)

    async def get_logs_for_job(
        self,
        job_id: str,
        limit: int = 100,
        offset: int = 0,
    ) -> Dict[str, Any]:
        """Get all audit entries for a job, ordered by sequence number."""
        index_key = f"audit:index:job:{job_id}"
        seq_nums = await self._redis.lrange(index_key, offset, offset + limit - 1)

        logs = []
        for seq_num in seq_nums:
            if isinstance(seq_num, bytes):
                seq_num = seq_num.decode()
            record = await self.get_audit_record(f"audit:entry:{seq_num}")
            if record:
                logs.append(record)

        total = await self._redis.llen(index_key) or 0

        return {
            "job_id": job_id,
            "logs": logs,
            "total": total,
            "limit": limit,
            "offset": offset,
        }

    async def get_all_logs(
        self,
        limit: int = 100,
        offset: int = 0,
    ) -> Dict[str, Any]:
        """Get audit entries in global sequence order from the durable store."""
        raw_seq = await self._redis.get("audit:sequence")
        if raw_seq is None:
            return {"logs": [], "total": 0, "limit": limit, "offset": offset}
        max_seq = int(raw_seq)
        if max_seq <= 0:
            return {"logs": [], "total": 0, "limit": limit, "offset": offset}
        start = offset + 1
        end = min(max_seq, offset + limit)
        logs: List[Dict] = []
        for seq in range(start, end + 1):
            record = await self.get_audit_record(f"audit:entry:{seq}")
            if record:
                logs.append(record)
        return {"logs": logs, "total": max_seq, "limit": limit, "offset": offset}

    async def verify_chain_integrity(self) -> bool:
        """Verify HMAC chain integrity by walking global sequence order."""
        raw_seq = await self._redis.get("audit:sequence")
        if raw_seq is None:
            return True
        max_seq = int(raw_seq)
        prior_hash = ""
        for seq in range(1, max_seq + 1):
            record = await self.get_audit_record(f"audit:entry:{seq}")
            if not record:
                continue
            stored_prior = record.get("prior_hash", "")
            if stored_prior != prior_hash:
                logger.error(
                    f"Chain integrity violation at seq {record.get('sequence')}: prior_hash mismatch"
                )
                return False
            stored_hash = record.get("entry_hash", "")
            entry_copy = {k: v for k, v in record.items() if k not in ("entry_hash", "prior_hash")}
            recomputed_hash = self._compute_entry_hash(entry_copy, prior_hash)
            if recomputed_hash != stored_hash:
                logger.error(
                    f"Content tampering detected at seq {record.get('sequence')}: entry_hash mismatch"
                )
                return False
            prior_hash = stored_hash
        return True

    async def _send_to_siem(self, entry: Dict[str, Any]) -> None:
        """Send audit entry to a configured external evidence sink."""
        try:
            if not self._siem_endpoint:
                return

            export_entry = dict(entry)
            export_entry["exported_at"] = datetime.now(timezone.utc).isoformat()
            export_entry["audit_export_hash"] = hashlib.sha256(
                json.dumps(entry, sort_keys=True, default=str).encode()
            ).hexdigest()

            if self._siem_endpoint.startswith("file://"):
                raw_path = self._siem_endpoint.removeprefix("file://")
                if raw_path.startswith("/") and len(raw_path) > 2 and raw_path[2] == ":":
                    raw_path = raw_path[1:]
                path = Path(raw_path)
                path.parent.mkdir(parents=True, exist_ok=True)
                with path.open("a", encoding="utf-8") as fp:
                    fp.write(json.dumps(export_entry, sort_keys=True, default=str) + "\n")
                return

            if self._siem_endpoint.startswith(("https://", "http://")):
                import httpx

                async with httpx.AsyncClient(timeout=5.0) as client:
                    response = await client.post(self._siem_endpoint, json=export_entry)
                    response.raise_for_status()
                return

            raise ValueError(f"Unsupported SIEM endpoint scheme: {self._siem_endpoint}")
        except Exception as e:
            logger.error(f"Failed to send to SIEM: {e}")
            sequence = entry.get("sequence", "unknown")
            await self._persist_aux(
                self._export_failure_durable_key(sequence),
                {
                    "sequence": sequence,
                    "event_type": entry.get("event_type"),
                    "error": str(e),
                    "failed_at": datetime.now(timezone.utc).isoformat(),
                },
            )
