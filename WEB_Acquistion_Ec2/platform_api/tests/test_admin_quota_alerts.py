from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from fastapi import HTTPException

from platform_api.dependencies import require_admin
from platform_api.middleware.quota import QuotaMiddleware
from shared.exceptions import QuotaExceededError
from shared.notifications import (
    _explain_reason,
    send_cloudflare_alert,
    send_cloudflare_alert_sync,
)


def test_explain_reason_variants():
    assert "429" in _explain_reason("rate-limit 429")
    assert "Cloudflare" in _explain_reason("cloudflare challenge")
    assert "Akamai" in _explain_reason("akamai bot")
    assert "PerimeterX" in _explain_reason("perimeterx")
    assert "DataDome" in _explain_reason("datadome")
    assert "Imperva" in _explain_reason("incapsula")
    assert "Sucuri" in _explain_reason("sucuri")
    assert "403" in _explain_reason("http 403")
    assert "5xx" in _explain_reason("503 possible waf block")
    assert "anti-bot" in _explain_reason("mystery")


def test_send_alert_without_topic(monkeypatch):
    monkeypatch.delenv("ALERT_SNS_TOPIC_ARN", raising=False)
    assert send_cloudflare_alert_sync("d.com", "cloudflare") is False


def test_send_alert_publish_and_failure(monkeypatch):
    monkeypatch.setenv("ALERT_SNS_TOPIC_ARN", "arn:aws:sns:us-east-1:1:t")
    monkeypatch.setenv("AWS_REGION", "us-east-1")
    fake = MagicMock()
    with patch.dict("sys.modules", {"boto3": MagicMock(client=MagicMock(return_value=fake))}):
        assert send_cloudflare_alert_sync("d.com", "429", status_code=429, session_id="s") is True
        fake.publish.assert_called_once()
    boom = MagicMock(publish=MagicMock(side_effect=RuntimeError("nope")))
    with patch.dict("sys.modules", {"boto3": MagicMock(client=MagicMock(return_value=boom))}):
        assert send_cloudflare_alert_sync("d.com", "cf") is False


@pytest.mark.asyncio
async def test_send_alert_async(monkeypatch):
    monkeypatch.delenv("ALERT_SNS_TOPIC_ARN", raising=False)
    assert await send_cloudflare_alert("d.com", "cf") is False


@pytest.mark.asyncio
async def test_require_admin_paths():
    request = MagicMock()
    request.headers.get.return_value = ""
    with pytest.raises(HTTPException) as exc:
        await require_admin(request)
    assert exc.value.status_code == 403

    request.headers.get.return_value = "k"
    request.app.state.key_store.is_admin = AsyncMock(return_value=True)
    assert await require_admin(request) == "k"

    request.app.state.key_store.is_admin = AsyncMock(return_value=False)
    request.app.state.settings.admin_api_keys = ["k"]
    assert await require_admin(request) == "k"

    request.app.state.settings.admin_api_keys = []
    with pytest.raises(HTTPException):
        await require_admin(request)


@pytest.mark.asyncio
async def test_quota_middleware_skips_and_enforces():
    mw = QuotaMiddleware(app=MagicMock())
    request = MagicMock()
    request.url.path = "/health"
    nxt = AsyncMock(return_value="ok")
    assert await mw.dispatch(request, nxt) == "ok"

    request.url.path = "/scrape"
    request.state.api_key = None
    assert await mw.dispatch(request, nxt) == "ok"

    request.state.api_key = "k"
    request.app.state.quota_store.check_and_increment = AsyncMock()
    assert await mw.dispatch(request, nxt) == "ok"

    request.app.state.quota_store.check_and_increment = AsyncMock(
        side_effect=QuotaExceededError(1, 1)
    )
    with pytest.raises(HTTPException) as exc:
        await mw.dispatch(request, nxt)
    assert exc.value.status_code == 430

    request.app.state.quota_store.check_and_increment = AsyncMock(side_effect=RuntimeError("x"))
    with pytest.raises(RuntimeError):
        await mw.dispatch(request, nxt)
