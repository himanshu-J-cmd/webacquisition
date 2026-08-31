import os
from functools import lru_cache
from pathlib import Path

from pydantic import model_validator
from shared.settings import BaseServiceSettings


PROJECT_ROOT = Path(__file__).resolve().parent.parent
KIA_OEM_DIR = PROJECT_ROOT.parent / "Kia_OEM"
DEFAULT_KIA_BROWSER_PROFILE = KIA_OEM_DIR / ".kia-browser-profile"

DEFAULT_SECRET = "change-me-in-production"
DEFAULT_OPERATOR_PASSWORD = "password"
DEFAULT_ADMIN_PASSWORD = "admin-password"
DEFAULT_JWT_KEY_ID = "local-hs256-v1"


class OrchestratorSettings(BaseServiceSettings):
    service_name: str = "orchestrator"
    host: str = "0.0.0.0"
    port: int = 8001

    browser_service_url: str = "http://browser-service:8002"
    egress_proxy_url: str = "http://egress-proxy:8080"
    # Optional secondary proxy tried when primary is unreachable (cloud failover).
    egress_proxy_url_fallback: str = ""
    # Set true to route host-run orchestrator through local mitmproxy (egress-proxy test mode).
    egress_proxy_enable_local: bool = False
    egress_proxy_retry_attempts: int = 2
    egress_proxy_retry_delay_seconds: float = 2.0
    egress_proxy_health_timeout_seconds: float = 5.0

    html_converter_backend: str = "crawl4ai"

    domain_lock_ttl_seconds: int = 5400
    job_state_ttl_seconds: int = 86400
    scrape_session_ttl_seconds: int = 7200  # Redis TTL for scrape session_id registry

    default_per_domain_delay_ms: int = 0
    default_delay_min_seconds: float = 5.0
    default_delay_max_seconds: float = 20.0
    # Seconds between browser actions/clicks (anti-bot pacing). The gap is jittered
    # uniformly in [min, max]; min=0 disables. max must be >= min to add jitter.
    # Session-wide defaults; per-host overrides live in DOMAIN_POLICIES (floor 5s
    # unless signed off). Clock is (session_id, family domain), including skip_navigation.
    min_action_interval_seconds: float = 5.0
    max_action_interval_seconds: float = 6.0
    # JSON from infra/lib/config/oem-domain-policy.ts (optional; empty = globals only).
    domain_policies: str = "{}"
    acquisition_session_max_seconds: int = 3600
    acquisition_pause_min_seconds: int = 300
    acquisition_pause_max_seconds: int = 900
    max_auth_retries: int = 1

    # Daily off-hours window: purge browser sessions at purge time (default 01:30 IST).
    acquisition_window_enabled: bool = True
    acquisition_window_timezone: str = "Asia/Kolkata"
    acquisition_window_purge_hour: int = 1
    acquisition_window_purge_minute: int = 30
    acquisition_window_resume_hour: int = 9
    acquisition_window_resume_minute: int = 0

    openai_api_key: str = ""
    anthropic_api_key: str = ""
    ollama_base_url: str = "http://ollama:11434"
    vllm_base_url: str = "http://vllm:8000"
    lmstudio_base_url: str = "http://host.docker.internal:1234"

    # Enterprise v2.2 auth
    jwt_secret_key: str = DEFAULT_SECRET
    jwt_access_ttl_minutes: int = 1440 # 24 hours
    jwt_refresh_ttl_days: int = 7
    jwt_issuer: str = "agentic-web-acquisition"
    jwt_audience: str = "agentic-web-acquisition-api"
    jwt_key_id: str = DEFAULT_JWT_KEY_ID

    # Enterprise v2.2 audit
    hmac_secret: str = DEFAULT_SECRET
    audit_retention_days: int = 90
    siem_endpoint: str = ""

    # Enterprise v2.2 encryption
    encryption_key: str = DEFAULT_SECRET
    app_envelope_encryption_enabled: bool = False
    # L1 action/HTML content cache (OEM path keys). Default 90 days, always plaintext.
    l1_cache_ttl_seconds: int = 90 * 24 * 3600
    l1_cache_encrypt: bool = False  # ignored; L1 HTML cache is never encrypted

    # Enterprise v2.3 KMS
    kms_backend: str = "local"  # "local", "aws_kms"
    kms_key_id: str = ""  # ARN for AWS KMS key
    kms_region: str = "us-east-1"

    # Enterprise v2.2 policy
    allowed_domains: list[str] = []

    # Enterprise v2.2 observability
    metrics_auth_required: bool = False

    # Crawler browser mode
    crawl4ai_browser_mode: str = "default"   # "default" | "stealth" | "undetected"
    crawl4ai_headless: bool = True            # False recommended when mode=undetected
    crawl4ai_enable_stealth: bool = False

    # Crawl4AI persistent profile (true persistence across restarts)
    # When enabled, Playwright uses the same profile dir (cookies/localStorage/etc).
    crawl4ai_user_data_dir: str = ""          # e.g. /data/crawl4ai-profile (or Windows path)
    crawl4ai_use_managed_browser: bool = False
    crawl4ai_use_persistent_context: bool = False

    # Per session_id → dedicated Chrome (OEM multi-tenant isolation)
    crawl4ai_isolated_sessions: bool = True
    crawl4ai_max_browser_sessions: int = 25
    crawl4ai_max_concurrent_scrapes: int = 25

    # Enterprise v2.4 production safety rails
    allow_default_credentials: bool = False
    operator_password: str = DEFAULT_OPERATOR_PASSWORD
    admin_password: str = DEFAULT_ADMIN_PASSWORD
    allowed_url_schemes: list[str] = ["http", "https"]
    allowed_url_ports: list[int] = [80, 443]

    @model_validator(mode="after")
    def resolve_browser_profile_dir(self):
        """Keep Kia browser profiles out of the orchestrator package tree."""
        raw = self.crawl4ai_user_data_dir.strip()
        if not raw:
            raw = os.getenv("KIA_USER_DATA_DIR", "").strip()
        if not raw:
            return self

        # Ignore host Windows paths when running in Linux/Docker (compose shell leakage).
        if os.name != "nt" and (":" in raw or "\\" in raw):
            self.crawl4ai_user_data_dir = ""
            self.crawl4ai_use_managed_browser = False
            self.crawl4ai_use_persistent_context = False
            return self

        path = Path(raw).expanduser()
        if not path.is_absolute():
            if path.name == ".kia-browser-profile" and KIA_OEM_DIR.is_dir():
                path = DEFAULT_KIA_BROWSER_PROFILE
            elif KIA_OEM_DIR.is_dir():
                path = (KIA_OEM_DIR / path).resolve()
            else:
                # Docker image has no Kia_OEM sibling — require an absolute profile path.
                self.crawl4ai_user_data_dir = ""
                return self
        else:
            path = path.resolve()

        try:
            path.relative_to(PROJECT_ROOT)
            in_package = True
        except ValueError:
            in_package = False

        if in_package:
            raise ValueError(
                "crawl4ai_user_data_dir must not be inside the orchestrator package. "
                f"Use the Kia_OEM profile instead: {DEFAULT_KIA_BROWSER_PROFILE}"
            )

        self.crawl4ai_user_data_dir = str(path)
        return self

    @model_validator(mode="after")
    def resolve_local_egress_proxy(self):
        """Host-run local dev: skip mitmproxy unless egress_proxy_enable_local is set."""
        if self.environment.lower() != "local" or self.egress_proxy_enable_local:
            return self
        url = (self.egress_proxy_url or "").strip()
        if url and ("localhost" in url or "127.0.0.1" in url):
            self.egress_proxy_url = ""
        return self

    @model_validator(mode="after")
    def validate_production_security(self):
        if self.environment.lower() in {"local", "test", "testing", "dev", "development"}:
            return self

        kms_backend = self.kms_backend.lower()
        weak_values = {
            "jwt_secret_key": self.jwt_secret_key,
            "hmac_secret": self.hmac_secret,
        }
        if self.app_envelope_encryption_enabled and kms_backend != "aws_kms":
            weak_values["encryption_key"] = self.encryption_key
        for name, value in weak_values.items():
            if value == DEFAULT_SECRET or len(value) < 32:
                raise ValueError(f"{name} must be a non-default 32+ character secret in production")

        if len(set(weak_values.values())) != len(weak_values):
            raise ValueError(f"{', '.join(weak_values.keys())} must be distinct in production")

        if not self.allow_default_credentials:
            if not self.operator_password or self.operator_password == DEFAULT_OPERATOR_PASSWORD:
                raise ValueError("OPERATOR_PASSWORD must be set to a non-empty, non-default value in production")
            if not self.admin_password or self.admin_password == DEFAULT_ADMIN_PASSWORD:
                raise ValueError("ADMIN_PASSWORD must be set to a non-empty, non-default value in production")

        if not self.allowed_domains:
            raise ValueError("ALLOWED_DOMAINS must be configured in production")

        if self.metrics_auth_required is False:
            raise ValueError("METRICS_AUTH_REQUIRED must be true in production")

        if not self.jwt_issuer or not self.jwt_audience or not self.jwt_key_id:
            raise ValueError("JWT_ISSUER, JWT_AUDIENCE, and JWT_KEY_ID must be configured in production")
        if self.jwt_key_id == DEFAULT_JWT_KEY_ID:
            raise ValueError("JWT_KEY_ID must be changed from the local default in production")

        if self.app_envelope_encryption_enabled and kms_backend == "aws_kms" and not self.kms_key_id:
            raise ValueError("KMS_KEY_ID must be set when KMS_BACKEND=aws_kms")

        return self


@lru_cache
def get_settings() -> OrchestratorSettings:
    return OrchestratorSettings()
