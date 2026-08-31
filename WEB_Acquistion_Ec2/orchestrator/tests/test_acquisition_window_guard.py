import pytest
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

from orchestrator.services.acquisition_window_guard import enforce_acquisition_window_open
from orchestrator.config import OrchestratorSettings
from shared.exceptions import AcquisitionWindowClosedError


def _settings(**overrides):
    base = {
        "environment": "test",
        "acquisition_window_enabled": True,
        "acquisition_window_timezone": "Asia/Kolkata",
        "acquisition_window_purge_hour": 1,
        "acquisition_window_purge_minute": 30,
        "acquisition_window_resume_hour": 9,
        "acquisition_window_resume_minute": 0,
        "jwt_secret_key": "test-jwt-secret-key-32-characters-min",
        "hmac_secret": "test-hmac-secret-key-32-characters-min",
        "encryption_key": "test-encryption-key-32-characters-min",
    }
    base.update(overrides)
    return OrchestratorSettings(**base)


def test_enforce_raises_during_off_hours(monkeypatch):
    settings = _settings()

    class FakeDatetime:
        @classmethod
        def now(cls, tz=None):
            return datetime(2026, 8, 11, 21, 0, tzinfo=timezone.utc)  # 02:30 IST

    monkeypatch.setattr("shared.acquisition_window.datetime", FakeDatetime)
    with pytest.raises(AcquisitionWindowClosedError) as exc_info:
        enforce_acquisition_window_open(settings)
    assert exc_info.value.acquisition_window_closed is True
    assert exc_info.value.window_resume_at


def test_enforce_allows_business_hours(monkeypatch):
    settings = _settings()

    class FakeDatetime:
        @classmethod
        def now(cls, tz=None):
            return datetime(2026, 8, 12, 6, 0, tzinfo=timezone.utc)  # 11:30 IST

    monkeypatch.setattr("shared.acquisition_window.datetime", FakeDatetime)
    enforce_acquisition_window_open(settings)


def test_enforce_skipped_when_disabled():
    settings = _settings(acquisition_window_enabled=False)
    enforce_acquisition_window_open(settings)


def test_enforce_skipped_for_domain_off_hours_override(monkeypatch):
    settings = _settings(
        domain_policies='{"special.example":{"working_hours_override":{"allow_off_hours":true}}}'
    )

    class FakeDatetime:
        @classmethod
        def now(cls, tz=None):
            return datetime(2026, 8, 11, 21, 0, tzinfo=timezone.utc)

    monkeypatch.setattr("shared.acquisition_window.datetime", FakeDatetime)
    enforce_acquisition_window_open(settings, "special.example")
    with pytest.raises(AcquisitionWindowClosedError):
        enforce_acquisition_window_open(settings, "kiatechinfo.snapon.com")
