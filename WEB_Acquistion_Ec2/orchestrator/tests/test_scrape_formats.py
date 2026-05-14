# Copyright (c) 2026 MOTOR Information Systems. All rights reserved.
#
# PROPRIETARY AND CONFIDENTIAL
# This software is the exclusive property of MOTOR Information Systems and its
# affiliates. It is protected by copyright law and international treaties.
# Unauthorized reproduction, distribution, disclosure, reverse engineering, or
# use of this software, in whole or in part, without the prior written consent
# of MOTOR Information Systems is strictly prohibited.
#
# PRIVACY NOTICE
# This software may process data about vehicles, dealers, and end users in
# connection with its operation. All data handling must comply with the MOTOR
# Information Systems Privacy Policy and applicable privacy laws including GDPR,
# CCPA, and any other regulations in force in the jurisdiction of use. This
# software must not be deployed to collect, store, or transmit personal data
# without appropriate authorisation, data-processing agreements, and security
# controls. Data subjects retain rights of access, correction, deletion, and
# portability as required by applicable law.
#
# For licensing or privacy inquiries: legal@motorinformationsystems.com
from orchestrator.routers.scrape import _document_payload
from shared.types import ExtractedDocument


def test_document_payload_includes_requested_formats_only():
    doc = ExtractedDocument(
        markdown="# Hello",
        html="<h1>Hello</h1>",
        json_data={"items": [1]},
        source_url="https://example.com",
        fetched_at="2026-01-01T00:00:00Z",
    )
    payload = _document_payload(doc, ["markdown"])
    assert payload["markdown"] == "# Hello"
    assert payload["html"] is None
    assert payload["json_data"] is None
    assert payload["markdown_bytes"] == len("# Hello".encode("utf-8"))
    assert payload["html_bytes"] == 0


def test_document_payload_reports_both_byte_counts():
    doc = ExtractedDocument(
        markdown="# Hello",
        html="<h1>Hello</h1>",
        source_url="https://example.com",
        fetched_at="2026-01-01T00:00:00Z",
    )
    payload = _document_payload(doc, ["markdown", "html"])
    assert payload["markdown_bytes"] == len("# Hello".encode("utf-8"))
    assert payload["html_bytes"] == len("<h1>Hello</h1>".encode("utf-8"))


def test_document_payload_returns_all_three_formats():
    doc = ExtractedDocument(
        markdown="# NBA Results",
        html="<html><body><h1>NBA</h1></body></html>",
        json_data={"events": [{"name": "Finals"}]},
        source_url="https://example.com/search?q=NBA",
        fetched_at="2026-01-01T00:00:00Z",
    )
    payload = _document_payload(doc, ["markdown", "html", "json"])
    assert payload["markdown"] == "# NBA Results"
    assert "<html>" in payload["html"]
    assert payload["json_data"] == {"events": [{"name": "Finals"}]}
    assert "<html>" not in (payload["markdown"] or "")
