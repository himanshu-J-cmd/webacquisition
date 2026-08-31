from __future__ import annotations
import json
import os
from pydantic_settings import BaseSettings, SettingsConfigDict


class EgressProxySettings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    listen_host: str = "0.0.0.0"
    listen_port: int = 8080
    redis_url: str = "redis://redis:6379/0"
    log_level: str = "INFO"

    # JSON string: {"example.com": {"requests_per_second": 1, "burst": 3}}
    domain_rate_limits: str = "{}"
    # OEM allowlist — used to lock acquisition hosts, not third-party CDNs (Usercentrics, etc.)
    allowed_domains: str = "[]"

    def get_limits(self) -> dict[str, dict]:
        try:
            return json.loads(self.domain_rate_limits)
        except Exception:
            return {}

    def get_allowed_domains(self) -> list[str]:
        try:
            parsed = json.loads(self.allowed_domains)
            return parsed if isinstance(parsed, list) else []
        except Exception:
            return []


_settings: EgressProxySettings | None = None


def get_settings() -> EgressProxySettings:
    global _settings
    if _settings is None:
        _settings = EgressProxySettings()
    return _settings
