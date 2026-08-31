from functools import lru_cache
from pydantic import model_validator
from shared.settings import BaseServiceSettings


DEFAULT_ADMIN_API_KEY = "change-me-in-env"


class PlatformAPISettings(BaseServiceSettings):
    service_name: str = "platform-api"
    host: str = "0.0.0.0"
    port: int = 8000

    orchestrator_url: str = "http://orchestrator:8001"

    default_quota: int = 10000
    admin_api_keys: list[str] = []

    @model_validator(mode="after")
    def validate_production_security(self):
        if self.environment.lower() in {"local", "test", "testing", "dev", "development"}:
            return self

        if not self.use_secrets_manager:
            raise ValueError("USE_SECRETS_MANAGER must be true for platform-api in production")
        if not self.secrets_manager_secret_id:
            raise ValueError("SECRETS_MANAGER_SECRET_ID must be set for platform-api in production")
        if any(key == DEFAULT_ADMIN_API_KEY or len(key) < 32 for key in self.admin_api_keys):
            raise ValueError("ADMIN_API_KEYS must not contain default or short keys in production")

        return self


@lru_cache
def get_settings() -> PlatformAPISettings:
    return PlatformAPISettings()
