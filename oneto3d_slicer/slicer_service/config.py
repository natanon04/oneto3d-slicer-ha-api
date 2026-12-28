from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str = "sqlite:///./slicer.db"
    redis_url: str = "redis://localhost:6379/0"
    slicer_engine: str = "orcaslicer"
    orcaslicer_bin: str = "orca-slicer"
    orca_preset_manifest: str = ""
    s3_endpoint: str = "http://localhost:9000"
    s3_bucket: str = "slicer"
    s3_access_key: str = "minioadmin"
    s3_secret_key: str = "minioadmin"
    s3_region: str = "us-east-1"
    job_max_execution_seconds: int = 1800
    # Orca is stopped above this. 0 turns the check off.
    job_max_rss_mb: int = 6144
    job_max_retries: int = 2
    job_stale_seconds: int = 120
    job_max_file_bytes: int = 209_715_200
    job_file_ttl_seconds: int = 604_800
    job_temp_root: str = "/tmp/slicer/jobs"
    log_level: str = "INFO"
    slicer_key_pepper: str = "change-me"
    slicer_bootstrap_api_key: str = ""
    rate_limit_public_per_minute: int = 30
    rate_limit_public_per_hour: int = 200
    rate_limit_public_max_concurrent: int = 1
    rate_limit_default_per_minute: int = 120
    rate_limit_default_per_hour: int = 2000
    rate_limit_default_max_concurrent: int = 10
    rq_queue_name: str = "slicer"
    convert_queue_name: str = "convert"
    convert_max_file_bytes: int = 31_457_280
    convert_max_execution_seconds: int = 60
    convert_max_rss_mb: int = 3072
    # A conversion nobody has started by then is dropped; the customer has left.
    convert_max_wait_seconds: int = 300
    convert_result_ttl_seconds: int = 3600
    # What this machine's worker takes on, in order. One worker on both queues
    # runs a single heavy job at a time.
    worker_queues: str = "slicer"
    storage_backend: str = "s3"
    storage_local_root: str = "/data/slicer-storage"
    profiles_dir: str = ""
    sse_poll_seconds: float = 0.5
    sse_max_rounds: int = 1200
    file_url_allowed_hosts: str = "app.oneto3d.com,localhost,127.0.0.1,host.docker.internal"
    callback_allowed_hosts: str = "app.oneto3d.com,localhost,127.0.0.1,host.docker.internal"
    allow_insecure_file_urls: bool = False
    file_download_timeout_seconds: int = 30
    callback_timeout_seconds: int = 10
    slicer_callback_secret: str = ""
    default_printer_profile: str = "bambu_a1"
    slicer_enable_docs: bool = False


@lru_cache
def get_settings() -> Settings:
    return Settings()
