import pytest
from orchestrator.services.token_usage_store import (
    InMemoryTokenUsageStore,
    build_token_usage_record,
    create_token_usage_store,
    _record_to_dynamo_item,
)
from shared.types import TokenUsageRecord
from unittest.mock import MagicMock


def test_build_token_usage_record_fields():
    record = build_token_usage_record(
        oem="nissan",
        user_id="usr_1",
        username="tester",
        input_tokens=100,
        output_tokens=50,
        provider="anthropic",
        model="claude-3-5-sonnet-20241022",
        operation="enrich",
        status="success",
        environment="prod",
        service="orchestrator",
        request_id="req_xyz",
        retention_days=365,
    )
    assert record.oem == "nissan"
    assert record.user_id == "usr_1"
    assert record.username == "tester"
    assert record.input_tokens == 100
    assert record.output_tokens == 50
    assert record.total_tokens == 150
    assert record.status == "success"
    assert record.environment == "prod"
    assert record.service == "orchestrator"
    assert record.request_id == "req_xyz"
    assert record.ttl > 0


def test_token_usage_record_to_dynamo_item_only_expected_keys():
    record = TokenUsageRecord(
        usage_id="id-1",
        created_at="2026-05-23T00:00:00+00:00",
        ttl=1780000000,
        oem="nissan",
        user_id="usr_1",
        username="tester",
        input_tokens=10,
        output_tokens=5,
        total_tokens=15,
        provider="openai",
        model="gpt-4o",
        operation="enrich",
        status="success",
        environment="prod",
        service="orchestrator",
        request_id="req_xyz",
    )
    item = record.to_dynamo_item()
    assert set(item.keys()) == {
        "usage_id",
        "created_at",
        "ttl",
        "oem",
        "user_id",
        "username",
        "input_tokens",
        "output_tokens",
        "total_tokens",
        "provider",
        "model",
        "operation",
        "status",
        "environment",
        "service",
        "request_id",
    }


@pytest.mark.asyncio
async def test_in_memory_token_usage_store_records():
    store = InMemoryTokenUsageStore()
    record = build_token_usage_record(
        oem="toyota",
        user_id="usr_2",
        username="alice",
        input_tokens=20,
        output_tokens=10,
        provider="anthropic",
        model="claude-3-5-sonnet-20241022",
        operation="enrich",
        status="success",
        environment="local",
        service="orchestrator",
        request_id="req_abc",
        retention_days=30,
    )
    await store.record(record)
    assert len(store.records) == 1
    assert store.records[0].oem == "toyota"


def test_create_token_usage_store_uses_in_memory_when_dynamodb_disabled():
    settings = MagicMock()
    settings.use_dynamodb = False
    store = create_token_usage_store(settings)
    assert isinstance(store, InMemoryTokenUsageStore)


def test_record_to_dynamo_item_types():
    record = build_token_usage_record(
        oem="nissan",
        user_id="usr_1",
        username="tester",
        input_tokens=1,
        output_tokens=2,
        provider="anthropic",
        model="claude",
        operation="enrich",
        status="success",
        environment="prod",
        service="orchestrator",
        request_id="req_xyz",
        retention_days=365,
    )
    item = _record_to_dynamo_item(record)
    assert item["usage_id"]["S"] == record.usage_id
    assert item["input_tokens"]["N"] == "1"
    assert item["status"]["S"] == "success"
    assert item["request_id"]["S"] == "req_xyz"
