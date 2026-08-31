#!/usr/bin/env python3
from unittest.mock import MagicMock

from shared.domain_block import detect_antibot
from egress_proxy.response_handler import inspect_upstream_response, handle_429
from shared.domain_block import BLOCKED_KEY_PREFIX

html = '<form id="challenge-form" action="/cdn-cgi/challenge-platform/h/b"></form>'
assert detect_antibot(200, html) == "Cloudflare challenge form"

flow = MagicMock()
flow.response.status_code = 200
flow.response.headers = {}
flow.response.content = html.encode()
redis = MagicMock()
assert inspect_upstream_response(flow, redis, "oem.example.com") is True
assert flow.response.status_code == 531

flow2 = MagicMock()
flow2.response.status_code = 429
flow2.response.headers = {}
flow2.response.content = b""
redis2 = MagicMock()
handle_429(flow2, redis2, "rate.example.com")
_, kwargs = redis2.set.call_args
assert "ex" not in kwargs
assert flow2.response.status_code == 531

print("egress-proxy integration: PASS")
