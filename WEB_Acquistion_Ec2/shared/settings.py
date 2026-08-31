from pydantic_settings import BaseSettings, SettingsConfigDict


class BaseServiceSettings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    log_level: str = "INFO"
    environment: str = "local"

    redis_url: str = "redis://redis:6379/0"

    cache_backend: str = "local_fs"
    cache_local_dir: str = "/cache"
    aws_region: str = "us-east-1"
    s3_l1_bucket: str = ""
    s3_l2_bucket: str = ""

    use_dynamodb: bool = False
    dynamodb_locks_table: str = "scraper-domain-locks"
    dynamodb_jobs_table: str = "scraper-jobs"
    dynamodb_token_usage_table: str = "scraper-llm-token-usage"
    token_usage_retention_days: int = 365

    use_secrets_manager: bool = False
    secrets_manager_secret_id: str = ""
