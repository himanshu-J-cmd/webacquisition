import httpx
import pytest
from fastapi import HTTPException

from platform_api.services.upstream_errors import upstream_error_detail, raise_upstream_http_error


def test_upstream_error_detail_parses_json():
    resp = httpx.Response(503, json={"status": "error", "code": 503, "detail": "busy"})
    assert upstream_error_detail(resp) == {"status": "error", "code": 503, "detail": "busy"}


def test_upstream_error_detail_wraps_plain_text():
    resp = httpx.Response(500, text="Internal Server Error")
    detail = upstream_error_detail(resp)
    assert detail["code"] == 500
    assert detail["upstream_text"] == "Internal Server Error"


def test_raise_upstream_http_error_preserves_status_code():
    resp = httpx.Response(500, text="boom")
    with pytest.raises(HTTPException) as exc_info:
        raise_upstream_http_error(resp)
    assert exc_info.value.status_code == 500
    assert exc_info.value.detail["upstream_text"] == "boom"
