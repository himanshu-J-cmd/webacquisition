"""Domain-level distributed lock.

Two backends share the same interface:

* ``RedisDomainLockService``   – SET NX EX; used in local/dev (USE_DYNAMODB=false).
* ``DynamoDBDomainLockService`` – conditional PutItem; used in production Fargate
  (USE_DYNAMODB=true).  DynamoDB provides true durability across ElastiCache
  restarts, AZ failovers, and node replacements.

Use ``create_domain_lock_service(settings, redis_client)`` to get the right
implementation for the current environment.
"""
from __future__ import annotations

import time
from abc import ABC, abstractmethod
from typing import TYPE_CHECKING

import redis.asyncio as aioredis
from shared.exceptions import DomainLockError

if TYPE_CHECKING:
    from orchestrator.config import OrchestratorSettings


# ---------------------------------------------------------------------------
# Abstract base
# ---------------------------------------------------------------------------

class BaseDomainLockService(ABC):
    @abstractmethod
    async def acquire(self, domain: str, job_id: str) -> None:
        """Acquire the lock for *domain* on behalf of *job_id*.

        Raises:
            DomainLockError: if the domain is already locked by another job.
        """

    @abstractmethod
    async def release(self, domain: str, job_id: str) -> bool:
        """Release the lock only if *job_id* is the current holder.

        Returns True if released, False if the lock was held by someone else.
        """

    @abstractmethod
    async def force_release(self, domain: str) -> bool:
        """Unconditionally remove the lock (admin / cleanup path)."""

    @abstractmethod
    async def get_holder(self, domain: str) -> str | None:
        """Return the job_id holding the lock, or None if unlocked."""

    async def refresh(self, domain: str, job_id: str) -> bool:
        """Extend lock TTL when *job_id* is the current holder."""
        return False


# ---------------------------------------------------------------------------
# Redis backend  (local / dev)
# ---------------------------------------------------------------------------

class RedisDomainLockService(BaseDomainLockService):
    """Domain lock backed by Redis SET NX EX.

    Suitable for local development and single-node deployments.  Not durable
    across ElastiCache restarts — use DynamoDBDomainLockService in production.
    """

    PREFIX = "domainlock:"

    def __init__(self, redis_client: aioredis.Redis, ttl_seconds: int = 3600):
        self._redis = redis_client
        self._ttl = ttl_seconds

    def _key(self, domain: str) -> str:
        return f"{self.PREFIX}{domain}"

    async def acquire(self, domain: str, job_id: str) -> None:
        set_result = await self._redis.set(
            self._key(domain), job_id, nx=True, ex=self._ttl
        )
        if not set_result:
            holder = await self._redis.get(self._key(domain))
            holder_id = holder.decode() if isinstance(holder, bytes) else (holder or "unknown")
            raise DomainLockError(holder_job_id=holder_id, domain=domain)

    async def release(self, domain: str, job_id: str) -> bool:
        current = await self._redis.get(self._key(domain))
        current_str = current.decode() if isinstance(current, bytes) else current
        if current_str == job_id:
            await self._redis.delete(self._key(domain))
            return True
        return False

    async def force_release(self, domain: str) -> bool:
        return bool(await self._redis.delete(self._key(domain)))

    async def get_holder(self, domain: str) -> str | None:
        val = await self._redis.get(self._key(domain))
        return val.decode() if isinstance(val, bytes) else val

    async def refresh(self, domain: str, job_id: str) -> bool:
        current = await self._redis.get(self._key(domain))
        current_str = current.decode() if isinstance(current, bytes) else current
        if current_str == job_id:
            await self._redis.expire(self._key(domain), self._ttl)
            return True
        return False


# ---------------------------------------------------------------------------
# DynamoDB backend  (production Fargate)
# ---------------------------------------------------------------------------

class DynamoDBDomainLockService(BaseDomainLockService):
    """Domain lock backed by DynamoDB conditional writes.

    Table schema (provisioned by CDK ``PlatformData`` construct):
      - Partition key : ``domain``  (STRING)
      - TTL attribute : ``ttl``     (Number — Unix timestamp)
      - Extra attribute: ``job_id`` (STRING)

    Acquire uses ``attribute_not_exists(domain) OR ttl < :now`` so that expired
    locks (not yet cleaned up by DynamoDB TTL) are treated as available.
    Release uses a conditional delete so only the lock holder can remove it.
    """

    def __init__(self, table_name: str, region: str, ttl_seconds: int = 3600):
        self._table = table_name
        self._region = region
        self._ttl = ttl_seconds

        import aioboto3
        self._session = aioboto3.Session()

    async def acquire(self, domain: str, job_id: str) -> None:
        from botocore.exceptions import ClientError

        now = int(time.time())
        expires = now + self._ttl

        try:
            async with self._session.client("dynamodb", region_name=self._region) as ddb:
                await ddb.put_item(
                    TableName=self._table,
                    Item={
                        "domain": {"S": domain},
                        "job_id": {"S": job_id},
                        "ttl": {"N": str(expires)},
                    },
                    # Allow the write only when:
                    #   (a) no item exists for this domain, OR
                    #   (b) the existing item's TTL has already passed
                    #       (DynamoDB TTL deletion is eventually consistent —
                    #        up to ~48 h after expiry).
                    ConditionExpression="attribute_not_exists(#d) OR #ttl < :now",
                    ExpressionAttributeNames={"#d": "domain", "#ttl": "ttl"},
                    ExpressionAttributeValues={":now": {"N": str(now)}},
                )
        except ClientError as exc:
            if exc.response["Error"]["Code"] == "ConditionalCheckFailedException":
                holder = await self.get_holder(domain)
                raise DomainLockError(
                    holder_job_id=holder or "unknown", domain=domain
                )
            raise

    async def release(self, domain: str, job_id: str) -> bool:
        from botocore.exceptions import ClientError

        try:
            async with self._session.client("dynamodb", region_name=self._region) as ddb:
                await ddb.delete_item(
                    TableName=self._table,
                    Key={"domain": {"S": domain}},
                    ConditionExpression="job_id = :job_id",
                    ExpressionAttributeValues={":job_id": {"S": job_id}},
                )
            return True
        except ClientError as exc:
            if exc.response["Error"]["Code"] == "ConditionalCheckFailedException":
                return False
            raise

    async def force_release(self, domain: str) -> bool:
        async with self._session.client("dynamodb", region_name=self._region) as ddb:
            await ddb.delete_item(
                TableName=self._table,
                Key={"domain": {"S": domain}},
            )
        return True

    async def get_holder(self, domain: str) -> str | None:
        async with self._session.client("dynamodb", region_name=self._region) as ddb:
            resp = await ddb.get_item(
                TableName=self._table,
                Key={"domain": {"S": domain}},
            )
        item = resp.get("Item")
        if not item:
            return None
        # DynamoDB TTL cleanup is eventually consistent — treat expired items as vacant.
        ttl = int(item.get("ttl", {}).get("N", 0))
        if ttl < int(time.time()):
            return None
        return item.get("job_id", {}).get("S")

    async def refresh(self, domain: str, job_id: str) -> bool:
        from botocore.exceptions import ClientError

        expires = int(time.time()) + self._ttl
        try:
            async with self._session.client("dynamodb", region_name=self._region) as ddb:
                await ddb.update_item(
                    TableName=self._table,
                    Key={"domain": {"S": domain}},
                    UpdateExpression="SET #ttl = :ttl",
                    ConditionExpression="job_id = :job_id",
                    ExpressionAttributeNames={"#ttl": "ttl"},
                    ExpressionAttributeValues={
                        ":ttl": {"N": str(expires)},
                        ":job_id": {"S": job_id},
                    },
                )
            return True
        except ClientError as exc:
            if exc.response["Error"]["Code"] == "ConditionalCheckFailedException":
                return False
            raise


# ---------------------------------------------------------------------------
# Backward-compat alias  (existing code imports DomainLockService directly)
# ---------------------------------------------------------------------------

# Keep the old name pointing at the Redis implementation so that any code
# importing ``DomainLockService`` without going through the factory continues
# to work in local/test environments without changes.
DomainLockService = RedisDomainLockService


# ---------------------------------------------------------------------------
# Factory
# ---------------------------------------------------------------------------

def create_domain_lock_service(
    settings: "OrchestratorSettings",
    redis_client: aioredis.Redis,
) -> BaseDomainLockService:
    """Return the appropriate domain lock backend for the current environment.

    * ``USE_DYNAMODB=true``  → DynamoDBDomainLockService  (production Fargate)
    * otherwise             → RedisDomainLockService      (local / dev)
    """
    if settings.use_dynamodb:
        return DynamoDBDomainLockService(
            table_name=settings.dynamodb_locks_table,
            region=settings.aws_region,
            ttl_seconds=settings.domain_lock_ttl_seconds,
        )
    return RedisDomainLockService(redis_client, settings.domain_lock_ttl_seconds)
