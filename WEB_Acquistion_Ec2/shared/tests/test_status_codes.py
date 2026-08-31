from shared.status_codes import MESSAGES, PlatformStatus


def test_platform_status_codes_and_messages():
    assert PlatformStatus.UNAUTHORIZED == 401
    assert PlatformStatus.TARGET_BLOCKED == 531
    assert set(MESSAGES) == set(PlatformStatus)
    assert "API key" in MESSAGES[PlatformStatus.UNAUTHORIZED]
