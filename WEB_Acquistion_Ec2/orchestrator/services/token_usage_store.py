from __future__ import annotations

import uuid
from abc import ABC, abstractmethod
from datetime import datetime, timezone, timedelta
from typing import TYPE_CHECKING

import aioboto3

from shared.types import TokenUsageRecord

if TYPE_CHECKING:
    from shared.settings import BaseServiceSettings


class TokenUsageStore(ABC):
    @abstractmethod
    async def record(self, record: TokenUsageRecord) -> None: ...


class InMemoryTokenUsageStore(TokenUsageStore):
    """Local dev fallback when DynamoDB is disabled."""

    def __init__(self) -> None:
        self.records: list[TokenUsageRecord] = []

    async def record(self, record: TokenUsageRecord) -> None:
        self.records.append(record)


class DynamoDBTokenUsageStore(TokenUsageStore):
    def __init__(self, table_name: str, region: str) -> None:
        self._table_name = table_name
        self._region = region
        self._session = aioboto3.Session()

    async def record(self, record: TokenUsageRecord) -> None:
        async with self._session.client("dynamodb", region_name=self._region) as dynamodb:
            await dynamodb.put_item(
                TableName=self._table_name,
                Item=_record_to_dynamo_item(record),
            )


def _record_to_dynamo_item(record: TokenUsageRecord) -> dict:
    item: dict[str, dict] = {}
    for key, value in record.to_dynamo_item().items():
        if isinstance(value, bool):
            item[key] = {"BOOL": value}
        elif isinstance(value, int):
            item[key] = {"N": str(value)}
        else:
            item[key] = {"S": str(value)}
    return item


def build_token_usage_record(
    *,
    oem: str,
    user_id: str,
    username: str,
    input_tokens: int,
    output_tokens: int,
    provider: str,
    model: str,
    operation: str,
    status: str,
    environment: str,
    service: str,
    request_id: str,
    retention_days: int,
) -> TokenUsageRecord:
    now = datetime.now(timezone.utc)
    ttl = int((now + timedelta(days=retention_days)).timestamp())
    total_tokens = input_tokens + output_tokens
    return TokenUsageRecord(
        usage_id=str(uuid.uuid4()),
        created_at=now.isoformat(),
        ttl=ttl,
        oem=oem,
        user_id=user_id,
        username=username,
        input_tokens=input_tokens,
        output_tokens=output_tokens,
        total_tokens=total_tokens,
        provider=provider,
        model=model,
        operation=operation,
        status=status,
        environment=environment,
        service=service,
        request_id=request_id,
    )


def create_token_usage_store(settings: BaseServiceSettings) -> TokenUsageStore:
    if settings.use_dynamodb:
        return DynamoDBTokenUsageStore(
            table_name=settings.dynamodb_token_usage_table,
            region=settings.aws_region,
        )
    return InMemoryTokenUsageStore()


def resolve_request_id(request) -> str:
    for header in ("x-request-id", "x-correlation-id"):
        value = request.headers.get(header)
        if value:
            return value
    return f"req_{uuid.uuid4().hex[:12]}"
