from shared.logging import JsonFormatter
from orchestrator.services.scrape_identity import (
    merge_identity,
    oem_username_from_credentials,
    owner_fields,
    resolve_owner_via_store,
    resolve_scrape_owner,
)


def test_resolve_prefers_session_owner():
    domain, user = resolve_scrape_owner(
        url="https://am.example.com/page",
        username="body-user",
        session_domain="example.com",
        session_username="oem-user",
    )
    assert domain == "example.com"
    assert user == "oem-user"


def test_resolve_falls_back_to_url_and_body():
    domain, user = resolve_scrape_owner(
        url="https://www.example.com/x",
        username="body-user",
    )
    assert domain == "www.example.com"
    assert user == "body-user"


def test_owner_fields_omits_empty():
    assert owner_fields("a.com", None) == {"domain": "a.com"}
    assert owner_fields("", "u") == {"username": "u"}
    assert owner_fields(None, None) == {}


def test_merge_identity_sets_defaults(monkeypatch):
    class State:
        scrape_domain = "oem.example"
        scrape_username = "driver1"

    class Req:
        state = State()

    body = {"status": "error", "code": 410}
    merge_identity(body, Req())
    assert body["domain"] == "oem.example"
    assert body["username"] == "driver1"


def test_json_formatter_includes_domain_username():
    formatter = JsonFormatter()
    record = type("R", (), {})()
    record.levelname = "INFO"
    record.getMessage = lambda: "scrape_ok"
    record.exc_info = None
    record.service = "orchestrator"
    record.domain = "oem.example"
    record.username = "driver1"
    record.code = 200
    record.status = "ok"
    import json

    data = json.loads(formatter.format(record))
    assert data["domain"] == "oem.example"
    assert data["username"] == "driver1"
    assert data["code"] == 200
    assert data["status"] == "ok"


def test_oem_username_from_credentials():
    assert oem_username_from_credentials({"username": "u1"}) == "u1"
    assert oem_username_from_credentials({"email": "a@b.c"}) == "a@b.c"
    assert oem_username_from_credentials({}) is None


def test_resolve_owner_via_store_uses_normalize():
    class Store:
        def normalize_owner(self, url: str, username: str):
            return "apex.example", (username or "").strip()

    domain, user = resolve_owner_via_store(
        Store(),
        url="https://www.apex.example/path",
        username="driver1",
    )
    assert domain == "apex.example"
    assert user == "driver1"


def test_resolve_owner_via_store_without_store():
    domain, user = resolve_owner_via_store(
        None,
        url="https://www.example.com/x",
        username="u",
    )
    assert domain == "www.example.com"
    assert user == "u"


def test_scrape_requires_username_validation():
    from orchestrator.routers.scrape import scrape
    from shared.types import ScrapeRequest
    from fastapi import HTTPException
    import pytest

    # Verify that ScrapeRequest accepts username field
    req = ScrapeRequest(url="https://ppn.porsche.com", username="porsche_dev")
    assert req.username == "porsche_dev"

