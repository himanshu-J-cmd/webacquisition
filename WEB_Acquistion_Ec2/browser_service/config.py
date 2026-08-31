from functools import lru_cache
from shared.settings import BaseServiceSettings


class BrowserServiceSettings(BaseServiceSettings):
    service_name: str = "browser-service"
    host: str = "0.0.0.0"
    port: int = 8002

    max_sessions: int = 5
    session_max_duration_seconds: int = 600
    session_inactivity_timeout_seconds: int = 300

    egress_proxy_url: str = "http://egress-proxy:8080"
    browser_args: list[str] = ["--disable-dev-shm-usage"]


@lru_cache
def get_settings() -> BrowserServiceSettings:
    return BrowserServiceSettings()
