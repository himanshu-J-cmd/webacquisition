"""Regression tests for egress proxy SCA configuration controls."""

from __future__ import annotations

import json
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


def test_cryptography_timing_oracle_fix_is_build_enforced() -> None:
    security_requirements = (
        ROOT / "egress_proxy" / "requirements-security.txt"
    ).read_text(encoding="utf-8")
    dockerfile = (ROOT / "egress_proxy" / "Dockerfile").read_text(encoding="utf-8")

    assert "cryptography==50.0.0" in security_requirements
    assert "--no-deps --upgrade -r requirements-security.txt" in dockerfile
    assert "m.version('cryptography') == '50.0.0'" in dockerfile
    assert "mitmproxy==12.2.3" in (
        ROOT / "egress_proxy" / "requirements.txt"
    ).read_text(encoding="utf-8")


def test_http2_left_enabled_for_oem_tls_and_compose_stays_loopback() -> None:
    dockerfile = (ROOT / "egress_proxy" / "Dockerfile").read_text(encoding="utf-8")
    compose = (ROOT / "docker-compose.yml").read_text(encoding="utf-8")

    assert "http2=false" not in dockerfile
    assert '"127.0.0.1:8080:8080"' in compose


def test_sca_dispositions_document_current_mitmproxy_pin() -> None:
    policy = json.loads(
        (ROOT / "security" / "sca-risk-acceptance.json").read_text(encoding="utf-8")
    )

    assert "12.2.3" in policy["scope"]
    assert policy["review_due"] == "2026-11-06"
    assert policy["evidence"]["cryptography_50_compatible"] is True
    assert policy["evidence"]["resolved_cryptography"] == "50.0.0"
    assert policy["evidence"]["resolved_mitmproxy"] == "12.2.3"
    assert {item["package"] for item in policy["accepted_false_positives"]} == {"h2"}
    assert policy["accepted_false_positives"][0]["status"] == "accepted_residual_risk"
    assert "http2=false" not in policy["accepted_false_positives"][0]["rationale"]
    assert all(item["advisory_ids"] for item in policy["accepted_false_positives"])
    assert all(item["verification"] for item in policy["accepted_false_positives"])
    assert policy["deferred"] == []
    remediated = {item["package"] for item in policy["remediations"]}
    assert "cryptography" in remediated
    assert "mitmproxy" in remediated
