from shared.notifications import _build_alert


def test_build_alert_includes_detection_reason_and_block_type():
    reason = "Target site rate-limited (429 detected). Platform issued hard stop."
    subject, message = _build_alert(
        "nissan.oempartsonline.com",
        reason,
        status_code=531,
        session_id="sess-1",
        service="egress-proxy",
    )
    assert "nissan.oempartsonline.com" in subject
    assert "429 detected" in subject
    assert f"Detection reason: {reason}" in message
    assert "Block type:       rate_limit" in message
    assert "Detected by:      egress-proxy" in message
    assert "Session ID:       sess-1" in message


def test_build_alert_cloudflare_reason_in_subject():
    reason = "Cloudflare challenge form"
    subject, message = _build_alert(
        "oem.example.com",
        reason,
        status_code=200,
        session_id=None,
        service="orchestrator",
    )
    assert reason in subject
    assert f"Detection reason: {reason}" in message
    assert "Block type:       cloudflare" in message
