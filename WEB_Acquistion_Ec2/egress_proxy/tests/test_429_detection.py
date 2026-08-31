import json
import pytest
from unittest.mock import MagicMock, patch

from shared.domain_block import (
    ACTIVE_SESSION_PREFIX,
    ALERT_SENT_PREFIX,
    BLOCKED_KEY_PREFIX,
    antibot_from_crawl_stats,
    block_domain_sync,
    detect_antibot,
    domain_blocked_payload,
    get_block_reason_sync,
    is_domain_blocked_sync,
    release_domain_block_sync,
)

pytest.importorskip("mitmproxy")
from egress_proxy.response_handler import (  # noqa: E402
    handle_429,
    inspect_upstream_response,
)


def make_flow(status_code=429, body: bytes = b""):
    flow = MagicMock()
    flow.response.status_code = status_code
    flow.response.headers = {}
    flow.response.content = body
    return flow


def test_detect_cloudflare_challenge_platform():
    html = '<html><script src="/cdn-cgi/challenge-platform/h/b/scripts/main.js"></script></html>'
    assert detect_antibot(200, html) == "Cloudflare challenge platform"


def test_detect_403_short_body():
    assert detect_antibot(403, b"denied") == "HTTP 403 with short response body"


def test_detect_clean_page():
    html = "<html><body><h1>Welcome to our catalog</h1><p>Products</p></body></html>"
    assert detect_antibot(200, html) is None


def test_antibot_from_crawl_stats():
    stats = {"proxies_used": [{"blocked": True, "reason": "Cloudflare challenge"}]}
    assert antibot_from_crawl_stats(stats) == "Cloudflare challenge"


def test_handle_429_sets_blocked_key_without_ttl():
    redis = MagicMock()
    redis.set.return_value = True
    flow = make_flow(429)
    handle_429(flow, redis, "example.com")
    blocked_calls = [
        call for call in redis.set.call_args_list
        if call.args[0] == f"{BLOCKED_KEY_PREFIX}example.com"
    ]
    assert len(blocked_calls) == 1
    _, kwargs = blocked_calls[0]
    assert "ex" not in kwargs
    alert_calls = [
        call for call in redis.set.call_args_list
        if call.args[0] == f"{ALERT_SENT_PREFIX}example.com"
    ]
    assert len(alert_calls) == 1


def test_handle_429_converts_to_531():
    redis = MagicMock()
    flow = make_flow(429)
    handle_429(flow, redis, "example.com")
    assert flow.response.status_code == 531


def test_inspect_upstream_response_cloudflare_200():
    redis = MagicMock()
    redis.get.return_value = None
    body = b'<form id="challenge-form" action="/cdn-cgi/challenge-platform/h/b/flow/1"></form>'
    flow = make_flow(200, body)
    assert inspect_upstream_response(flow, redis, "oem.example.com") is True
    assert flow.response.status_code == 531


def test_inspect_skips_block_during_interactive_exempt():
    redis = MagicMock()
    redis.get.side_effect = lambda key: b"1" if str(key).startswith("interactive_exempt:") else None
    body = b'<form id="challenge-form" action="/cdn-cgi/challenge-platform/h/b/flow/1"></form>'
    flow = make_flow(200, body)
    assert inspect_upstream_response(flow, redis, "kiatechinfo.snapon.com") is False
    assert flow.response.status_code == 200


def test_inspect_blocks_oem_when_third_party_triggers_antibot():
    redis = MagicMock()
    redis.get.return_value = None
    flow = make_flow(403, b"denied")
    assert inspect_upstream_response(
        flow,
        redis,
        "app.usercentrics.eu",
        referer="https://www.partslink24.com/pl24-app/mini_parts/0/0",
    ) is True
    assert flow.response.status_code == 531
    blocked_calls = [
        call for call in redis.set.call_args_list
        if call.args[0] == f"{BLOCKED_KEY_PREFIX}www.partslink24.com"
    ]
    assert len(blocked_calls) == 1
    payload = json.loads(flow.response.content.decode())
    assert payload["domain"] == "www.partslink24.com"
    assert "app.usercentrics.eu" in payload["reason"]


def test_inspect_blocks_upstream_when_no_scrape_context():
    redis = MagicMock()
    redis.get.return_value = None
    flow = make_flow(403, b"denied")
    assert inspect_upstream_response(
        flow,
        redis,
        "app.usercentrics.eu",
    ) is True
    assert flow.response.status_code == 531
    blocked_calls = [
        call for call in redis.set.call_args_list
        if call.args[0] == f"{BLOCKED_KEY_PREFIX}app.usercentrics.eu"
    ]
    assert len(blocked_calls) == 1


def test_is_domain_blocked_true():
    redis = MagicMock()
    redis.get.return_value = b"Cloudflare challenge"
    assert is_domain_blocked_sync(redis, "example.com") is True


def test_release_domain_block():
    redis = MagicMock()
    redis.delete.return_value = 1
    assert release_domain_block_sync(redis, "example.com") is True


def test_domain_blocked_payload_from_redis_reason():
    payload = domain_blocked_payload(
        "rate.example.com",
        "Target site rate-limited (429 detected). Platform issued hard stop.",
    )
    assert payload["block_type"] == "rate_limit"
    assert "429" in payload["reason"]


def test_get_block_reason_sync():
    redis = MagicMock()
    redis.get.return_value = b"HTTP 403 with short response body"
    assert get_block_reason_sync(redis, "example.com") == "HTTP 403 with short response body"


def _alert_kwargs(mock_alert):
    assert mock_alert.called, "a target block must raise an alert"
    return mock_alert.call_args.kwargs


def test_alert_carries_session_id_from_request_header():
    redis = MagicMock()
    redis.set.return_value = True
    flow = make_flow(429)
    with patch("egress_proxy.response_handler.send_cloudflare_alert_sync") as alert:
        handle_429(flow, redis, "example.com", session_id="sess-from-header")
    assert _alert_kwargs(alert)["session_id"] == "sess-from-header"


def test_alert_falls_back_to_single_in_flight_session():
    """Shared-crawler traffic carries no header — the in-flight registry names it."""
    redis = MagicMock()
    redis.set.return_value = True
    redis.scan_iter.return_value = [f"{ACTIVE_SESSION_PREFIX}sess-in-flight".encode()]
    flow = make_flow(429)
    with patch("egress_proxy.response_handler.send_cloudflare_alert_sync") as alert:
        handle_429(flow, redis, "example.com")
    assert _alert_kwargs(alert)["session_id"] == "sess-in-flight"


def test_request_header_wins_over_registry_fallback():
    redis = MagicMock()
    redis.set.return_value = True
    redis.scan_iter.return_value = [f"{ACTIVE_SESSION_PREFIX}other-session".encode()]
    flow = make_flow(429)
    with patch("egress_proxy.response_handler.send_cloudflare_alert_sync") as alert:
        handle_429(flow, redis, "example.com", session_id="sess-exact")
    assert _alert_kwargs(alert)["session_id"] == "sess-exact"


def test_alert_reports_no_session_when_attribution_is_ambiguous():
    redis = MagicMock()
    redis.set.return_value = True
    redis.scan_iter.return_value = [
        f"{ACTIVE_SESSION_PREFIX}sess-a".encode(),
        f"{ACTIVE_SESSION_PREFIX}sess-b".encode(),
    ]
    flow = make_flow(429)
    with patch("egress_proxy.response_handler.send_cloudflare_alert_sync") as alert:
        handle_429(flow, redis, "example.com")
    assert _alert_kwargs(alert)["session_id"] is None


def test_subresource_block_attributed_to_page_session():
    """The usercentrics-style case: a third-party subresource 403 names the scrape."""
    redis = MagicMock()
    redis.set.return_value = True
    redis.get.return_value = None
    flow = make_flow(403, b"denied")
    with patch("egress_proxy.response_handler.send_cloudflare_alert_sync") as alert:
        blocked = inspect_upstream_response(
            flow, redis, "app.usercentrics.eu", session_id="sess-page"
        )
    assert blocked
    kwargs = _alert_kwargs(alert)
    assert kwargs["session_id"] == "sess-page"
    assert kwargs["status_code"] == 403
