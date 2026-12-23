from functools import lru_cache
from pathlib import Path
from typing import Literal
from urllib.parse import quote

from pydantic import Field, SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

ROOT_ENV_FILE = Path(__file__).resolve().parents[3] / ".env"


class Settings(BaseSettings):
    """Application settings. Required secrets have no defaults: startup fails if missing."""

    model_config = SettingsConfigDict(env_file=ROOT_ENV_FILE, extra="ignore")

    app_env: Literal["development", "test", "production"]

    postgres_host: str = "127.0.0.1"
    postgres_port: int = 5433
    postgres_db: str = "rehabmind"
    # Require TLS to the database (hosted Postgres such as Neon). Off for the in-stack one.
    postgres_ssl: bool = False
    postgres_app_password: SecretStr
    postgres_migrator_password: SecretStr

    redis_url: str = "redis://127.0.0.1:6379/0"
    redis_password: SecretStr

    s3_endpoint_url: str | None = None
    s3_region: str = "us-east-1"
    s3_bucket_audio: str = "ephemeral-audio"
    # Least-privilege application credentials (never the storage root account).
    s3_access_key: str
    s3_secret_key: SecretStr

    seed_dev_password: SecretStr | None = None

    audio_encryption_key: SecretStr
    audio_max_bytes: int = 2_000_000
    # Where encrypted audio waits for transcription. "file" = a local directory, for a
    # single-container deployment where the API and the worker share a filesystem.
    audio_store: Literal["s3", "file"] = "s3"
    audio_file_dir: str = "audio-store"
    # Generative AI. "ollama" = a real local transformer LLM via Ollama ($0, on-device);
    # "groq" = a hosted LLM (prompts leave this server); "fake" = offline deterministic
    # stand-in for tests; "none" disables AI.
    ai_provider: Literal["none", "fake", "ollama", "groq"] = "fake"
    # Share of deliberately faulty fake outputs, to exercise validation/fallback in demos.
    ai_fake_fault_rate: float = Field(default=0.2, ge=0, le=1)
    # Seconds per LLM call before the attempt counts as failed (then retry / fallback).
    ai_timeout_s: float = Field(default=20, gt=0, le=120)
    ollama_base_url: str = "http://127.0.0.1:11434"
    ollama_model: str = "qwen2.5:3b"
    # Hosted alternative for hosts too small for local models (data leaves the server).
    groq_api_key: SecretStr | None = None
    groq_base_url: str = "https://api.groq.com/openai/v1"
    groq_model: str = "openai/gpt-oss-20b"
    # Tried in order when the main model is rate limited (limits are per model).
    groq_fallback_models: list[str] = ["openai/gpt-oss-120b"]
    groq_speech_model: str = "whisper-large-v3-turbo"
    # "whisper" = faster-whisper on this machine; "groq" = hosted Whisper.
    speech_provider: Literal["whisper", "groq"] = "whisper"
    # Development-only "AI pipeline" view for demonstrations (refused in production).
    ai_demo_view: bool = False
    whisper_model: str = "small.en"
    whisper_device: str = "cpu"
    whisper_compute_type: str = "int8"
    # Whether a spoken answer the recogniser matched to the target counts as independent
    # naming for progression. Off until the recogniser passes Phase 2 part B: in the
    # synthetic-voice run it turned 16% of sound errors into the target word
    # (docs/validation/simulated.md). The patient still sees the answer as correct.
    speech_counts_for_progression: bool = False

    # Public demo: no sign-in. Every visitor gets a private, disposable patient and clinician
    # with made-up practice history (app.demo). Never for a site that holds real patients.
    open_demo: bool = False

    frontend_origins: list[str] = ["http://localhost:3000"]
    # Only trust X-Forwarded-For when a known proxy (the Next.js rewrite) fronts the API.
    trust_proxy_headers: bool = True

    session_idle_timeout_seconds: int = 30 * 60
    session_absolute_timeout_seconds: int = 12 * 60 * 60
    login_max_failures_per_account: int = 5
    login_max_attempts_per_ip: int = 30
    login_rate_window_seconds: int = 15 * 60

    @model_validator(mode="after")
    def _production_guards(self) -> "Settings":
        if "groq" in (self.ai_provider, self.speech_provider) and not self.groq_api_key:
            raise ValueError("GROQ_API_KEY is required when a groq provider is selected")
        if self.app_env == "production":
            if any(o.startswith("http://") for o in self.frontend_origins):
                raise ValueError("production origins must be https")
            if "*" in self.frontend_origins:
                raise ValueError("wildcard origin is not allowed")
            secrets = {
                "POSTGRES_APP_PASSWORD": self.postgres_app_password,
                "POSTGRES_MIGRATOR_PASSWORD": self.postgres_migrator_password,
                "REDIS_PASSWORD": self.redis_password,
                "S3_SECRET_KEY": self.s3_secret_key,
                "AUDIO_ENCRYPTION_KEY": self.audio_encryption_key,
            }
            weak = [
                name
                for name, value in secrets.items()
                if "change-me" in value.get_secret_value() or len(value.get_secret_value()) < 16
            ]
            if weak:
                raise ValueError(f"weak or placeholder secrets in production: {', '.join(weak)}")
            if self.ai_fake_fault_rate:
                raise ValueError("AI_FAKE_FAULT_RATE is a demo setting and must be 0 in production")
            if self.ai_demo_view:
                raise ValueError("AI_DEMO_VIEW is a development setting")
            if self.seed_dev_password is not None:
                raise ValueError("SEED_DEV_PASSWORD must not be set in production")
        return self

    @property
    def is_production(self) -> bool:
        return self.app_env == "production"

    @property
    def session_cookie_name(self) -> str:
        # __Host- prefix requires Secure; locally we run over http.
        return "__Host-rehabmind_session" if self.is_production else "rehabmind_session"

    def _db_url(self, user: str, password: SecretStr) -> str:
        pw = quote(password.get_secret_value(), safe="")
        return (
            f"postgresql+asyncpg://{user}:{pw}@{self.postgres_host}:"
            f"{self.postgres_port}/{self.postgres_db}"
            f"{'?ssl=require' if self.postgres_ssl else ''}"
        )

    @property
    def database_url(self) -> str:
        return self._db_url("rehabmind_app", self.postgres_app_password)

    @property
    def migration_database_url(self) -> str:
        return self._db_url("rehabmind_migrator", self.postgres_migrator_password)


@lru_cache
def get_settings() -> Settings:
    return Settings()  # type: ignore[call-arg]
