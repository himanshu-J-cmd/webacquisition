import pytest

from orchestrator.services.egress_proxy import is_proxy_connection_error
from orchestrator.services.status_mapper import map_upstream_error
from shared.exceptions import EgressProxyUnavailableError, FirecrawlUnavailableError


def test_is_proxy_connection_error_detects_chromium_marker():
    assert is_proxy_connection_error("Page.goto: net::ERR_PROXY_CONNECTION_FAILED")


def test_is_proxy_connection_error_ignores_unrelated_errors():
    assert not is_proxy_connection_error("Timeout 30000ms exceeded")


def test_map_upstream_error_maps_proxy_message():
    exc = RuntimeError("net::ERR_TUNNEL_CONNECTION_FAILED")
    result = map_upstream_error(exc, "example.com")
    assert isinstance(result, EgressProxyUnavailableError)
    assert result.status_code == 503


@pytest.mark.asyncio
async def test_probe_egress_proxy_accepts_mitmproxy_502(monkeypatch):
    from orchestrator.services import egress_proxy as mod

    class FakeResponse:
        status_code = 502

    class FakeClient:
        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            return None

        async def get(self, url):
            return FakeResponse()

    monkeypatch.setattr(mod.httpx, "AsyncClient", lambda **kwargs: FakeClient())
    assert await mod.probe_egress_proxy("http://localhost:8080") is True


@pytest.mark.asyncio
async def test_first_reachable_proxy_picks_first_responding(monkeypatch):
    from orchestrator.services import egress_proxy as mod

    async def fake_probe(url, timeout_seconds=5.0):
        return "good" in url

    monkeypatch.setattr(mod, "probe_egress_proxy", fake_probe)
    chosen = await mod.first_reachable_proxy(
        ["http://bad:8080", "http://good:8080"],
        timeout_seconds=1.0,
    )
    assert chosen == "http://good:8080"
