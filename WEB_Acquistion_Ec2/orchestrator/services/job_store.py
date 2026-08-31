"""Crawl job state and frontier persistence.

Two backends share the same interface:

* ``RedisJobStore``    – Redis strings with TTL; used in local/dev (USE_DYNAMODB=false).
* ``DynamoDBJobStore`` – DynamoDB PutItem/GetItem; used in production Fargate
  (USE_DYNAMODB=true).  DynamoDB provides true durability — job state and
  crawl frontier survive ElastiCache restarts, AZ failovers, and node
  replacements.

Frontier state is stored alongside job metadata in the same DynamoDB table
using the key ``"frontier:{job_id}"`` as the partition key value.  It is
gzip-compressed and base64-encoded before storage so that large URL sets
(thousands of pages) stay well inside DynamoDB's 400 KB item limit.

Use ``create_job_store(settings, redis_client)`` to get the right
implementation for the current environment.
"""
from __future__ import annotations

import base64
import gzip
import json
import time
from abc import ABC, abstractmethod
from datetime import datetime, timezone
from typing import TYPE_CHECKING

import redis.asyncio as aioredis
from shared.types import CrawlJob

if TYPE_CHECKING:
    from orchestrator.config import OrchestratorSettings


# ---------------------------------------------------------------------------
# Abstract base
# ---------------------------------------------------------------------------

class BaseJobStore(ABC):
    @abstractmethod
    async def create(self, job_id: str, seed_url: str, pages: list[str]) -> CrawlJob: ...

    @abstractmethod
    async def get(self, job_id: str) -> CrawlJob | None: ...

    @abstractmethod
    async def update(self, job: CrawlJob) -> None: ...

    @abstractmethod
    async def delete(self, job_id: str) -> bool: ...

    @abstractmethod
    async def set_frontier(self, job_id: str, frontier_state: dict) -> None: ...

    @abstractmethod
    async def get_frontier(self, job_id: str) -> dict | None: ...


# ---------------------------------------------------------------------------
# Redis backend  (local / dev)
# ---------------------------------------------------------------------------

class RedisJobStore(BaseJobStore):
    """Job store backed by Redis strings with TTL.

    Suitable for local development and single-node deployments.  Not durable
    across ElastiCache restarts — use DynamoDBJobStore in production.
    """

    PREFIX = "job:"
    FRONTIER_PREFIX = "frontier:"

    def __init__(self, redis_client: aioredis.Redis, ttl_seconds: int = 86400):
        self._redis = redis_client
        self._ttl = ttl_seconds

    def _key(self, job_id: str) -> str:
        return f"{self.PREFIX}{job_id}"

    def _frontier_key(self, job_id: str) -> str:
        return f"{self.FRONTIER_PREFIX}{job_id}"

    async def create(self, job_id: str, seed_url: str, pages: list[str]) -> CrawlJob:
        now = datetime.now(timezone.utc).isoformat()
        job = CrawlJob(
            job_id=job_id,
            seed_url=seed_url,
            status="pending",
            total_pages=len(pages),
            pages=pages,
            created_at=now,
            updated_at=now,
        )
        await self._redis.set(self._key(job.job_id), job.model_dump_json(), ex=self._ttl)
        return job

    async def get(self, job_id: str) -> CrawlJob | None:
        data = await self._redis.get(self._key(job_id))
        if not data:
            return None
        return CrawlJob.model_validate_json(data)

    async def update(self, job: CrawlJob) -> None:
        job.updated_at = datetime.now(timezone.utc).isoformat()
        await self._redis.set(self._key(job.job_id), job.model_dump_json(), ex=self._ttl)

    async def delete(self, job_id: str) -> bool:
        return bool(await self._redis.delete(self._key(job_id)))

    async def set_frontier(self, job_id: str, frontier_state: dict) -> None:
        await self._redis.set(
            self._frontier_key(job_id),
            json.dumps(frontier_state, default=str),
            ex=self._ttl,
        )

    async def get_frontier(self, job_id: str) -> dict | None:
        data = await self._redis.get(self._frontier_key(job_id))
        if not data:
            return None
        return json.loads(data)


# ---------------------------------------------------------------------------
# DynamoDB backend  (production Fargate)
# ---------------------------------------------------------------------------

class DynamoDBJobStore(BaseJobStore):
    """Job store backed by DynamoDB PutItem / GetItem.

    Table schema (provisioned by CDK ``PlatformData`` construct):
      - Partition key : ``job_id``  (STRING)
      - TTL attribute : ``ttl``     (Number — Unix timestamp)
      - Data attribute: ``data``    (STRING — JSON or compressed JSON)

    Both job records and frontier records live in the same table:
      - Job record     : ``job_id = "<uuid>"``
      - Frontier record: ``job_id = "frontier:<uuid>"``

    Frontier state is gzip-compressed + base64-encoded before storage so that
    crawls with thousands of visited URLs stay well inside DynamoDB's 400 KB
    item limit (a 1 000-URL frontier compresses to ~15–20 KB).
    """

    FRONTIER_PREFIX = "frontier:"

    def __init__(self, table_name: str, region: str, ttl_seconds: int = 86400):
        self._table = table_name
        self._region = region
        self._ttl = ttl_seconds

        import aioboto3
        self._session = aioboto3.Session()

    def _expires(self) -> int:
        return int(time.time()) + self._ttl

    async def create(self, job_id: str, seed_url: str, pages: list[str]) -> CrawlJob:
        now = datetime.now(timezone.utc).isoformat()
        job = CrawlJob(
            job_id=job_id,
            seed_url=seed_url,
            status="pending",
            total_pages=len(pages),
            pages=pages,
            created_at=now,
            updated_at=now,
        )
        async with self._session.client("dynamodb", region_name=self._region) as ddb:
            await ddb.put_item(
                TableName=self._table,
                Item={
                    "job_id": {"S": job.job_id},
                    "data": {"S": job.model_dump_json()},
                    "ttl": {"N": str(self._expires())},
                },
            )
        return job

    async def get(self, job_id: str) -> CrawlJob | None:
        async with self._session.client("dynamodb", region_name=self._region) as ddb:
            resp = await ddb.get_item(
                TableName=self._table,
                Key={"job_id": {"S": job_id}},
            )
        item = resp.get("Item")
        if not item:
            return None
        return CrawlJob.model_validate_json(item["data"]["S"])

    async def update(self, job: CrawlJob) -> None:
        job.updated_at = datetime.now(timezone.utc).isoformat()
        async with self._session.client("dynamodb", region_name=self._region) as ddb:
            await ddb.put_item(
                TableName=self._table,
                Item={
                    "job_id": {"S": job.job_id},
                    "data": {"S": job.model_dump_json()},
                    "ttl": {"N": str(self._expires())},
                },
            )

    async def delete(self, job_id: str) -> bool:
        async with self._session.client("dynamodb", region_name=self._region) as ddb:
            await ddb.delete_item(
                TableName=self._table,
                Key={"job_id": {"S": job_id}},
            )
            # Also remove the associated frontier record if it exists.
            await ddb.delete_item(
                TableName=self._table,
                Key={"job_id": {"S": f"{self.FRONTIER_PREFIX}{job_id}"}},
            )
        return True

    async def set_frontier(self, job_id: str, frontier_state: dict) -> None:
        """Persist frontier state (visited URLs, pending queue, filters) to DynamoDB.

        The frontier is stored as a separate item in the same table using
        ``"frontier:{job_id}"`` as the partition key.  State is gzip-compressed
        and base64-encoded to handle large URL sets within the 400 KB item limit.
        """
        raw = json.dumps(frontier_state, default=str).encode()
        compressed = base64.b64encode(gzip.compress(raw)).decode()
        async with self._session.client("dynamodb", region_name=self._region) as ddb:
            await ddb.put_item(
                TableName=self._table,
                Item={
                    "job_id": {"S": f"{self.FRONTIER_PREFIX}{job_id}"},
                    "data": {"S": compressed},
                    "ttl": {"N": str(self._expires())},
                },
            )

    async def get_frontier(self, job_id: str) -> dict | None:
        async with self._session.client("dynamodb", region_name=self._region) as ddb:
            resp = await ddb.get_item(
                TableName=self._table,
                Key={"job_id": {"S": f"{self.FRONTIER_PREFIX}{job_id}"}},
            )
        item = resp.get("Item")
        if not item:
            return None
        compressed = base64.b64decode(item["data"]["S"].encode())
        return json.loads(gzip.decompress(compressed).decode())


# ---------------------------------------------------------------------------
# Backward-compat alias  (existing code imports JobStore directly)
# ---------------------------------------------------------------------------

# Keep the old name pointing at the Redis implementation so that any code
# importing ``JobStore`` without going through the factory continues to work
# in local/test environments without changes.
JobStore = RedisJobStore


# ---------------------------------------------------------------------------
# Factory
# ---------------------------------------------------------------------------

def create_job_store(
    settings: "OrchestratorSettings",
    redis_client: aioredis.Redis,
) -> BaseJobStore:
    """Return the appropriate job store backend for the current environment.

    * ``USE_DYNAMODB=true``  → DynamoDBJobStore  (production Fargate)
    * otherwise             → RedisJobStore      (local / dev)
    """
    if settings.use_dynamodb:
        return DynamoDBJobStore(
            table_name=settings.dynamodb_jobs_table,
            region=settings.aws_region,
            ttl_seconds=settings.job_state_ttl_seconds,
        )
    return RedisJobStore(redis_client, settings.job_state_ttl_seconds)
