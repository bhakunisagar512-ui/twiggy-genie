import logging
from functools import lru_cache
from pydantic import ValidationError, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    # hide_input_in_errors: a ValidationError must never echo a rejected value (it could be a secret)
    model_config = SettingsConfigDict(env_file=(".env", "../.env"), extra="ignore", hide_input_in_errors=True)

    anthropic_api_key: str = ""
    anthropic_model: str = "claude-haiku-5-5"
    database_url: str = "sqlite:///./twiggy.db"
    jwt_secret_key: str = "dev-insecure-secret-change-me-please-32b"
    jwt_algorithm: str = "HS256"
    access_token_expire_minutes: int = 1440
    mcp_server_url: str = "http://localhost:8000/mcp"
    public_base_url: str = ""        # this backend's own public origin (e.g. https://api.example.com); optional on Render
    render_external_url: str = ""    # set automatically by Render (RENDER_EXTERNAL_URL)
    frontend_url: str = "http://localhost:5173"
    environment: str = "development"

    deepgram_api_key: str = ""            # server-side only; never sent to the browser
    deepgram_stt_model: str = "nova-3"
    deepgram_tts_model: str = "aura-2-thalia-en"
    deepgram_base_url: str = "https://api.deepgram.com"
    voice_max_audio_bytes: int = 5_000_000
    voice_rate_per_minute: int = 30

    bcrypt_rounds: int = 12
    enable_eval_token: bool = True
    confirmation_ttl_seconds: int = 300
    high_value_threshold: int = 2000
    delivery_fee: int = 25
    free_delivery_above: int = 500
    courier_speed_kmph: float = 30.0
    handoff_minutes: int = 3
    sim_enabled: bool = True
    sim_step_seconds: int = 20
    cancel_window_seconds: int = 180          # user may cancel for exactly this long after placement
    sim_accept_seconds: int = 15              # simulated restaurant accepts this long after AWAITING_ACCEPTANCE; <0 = never
    internal_api_token: str = ""              # empty = internal acceptance endpoint disabled (404)
    agent_max_iterations: int = 8
    agent_max_tokens: int = 1024
    agent_history_full_turns: int = 3
    price_input_per_mtok: float = 1.0
    price_output_per_mtok: float = 5.0
    price_cache_read_per_mtok: float = 0.1
    price_cache_write_per_mtok: float = 1.25

    @field_validator("deepgram_api_key", mode="before")
    @classmethod
    def _normalize_deepgram_key(cls, v):
        """Pasted env values often carry a trailing space/newline, which makes the HTTP library refuse the Authorization
        header. Trim surrounding whitespace only; never strip quotes; reject CR/LF inside the key (never repair silently).
        An empty/whitespace-only value means 'voice not configured'. Messages never contain the value."""
        if v is None:
            return ""
        if not isinstance(v, str):
            raise ValueError("DEEPGRAM_API_KEY must be a string")
        core = v.strip()
        if "\r" in core or "\n" in core:
            raise ValueError("DEEPGRAM_API_KEY contains a line break (CR/LF) inside the value; re-enter the key on a single line")
        if len(core) != len(v):
            logging.getLogger("twiggy.config").warning(
                "DEEPGRAM_API_KEY had %d surrounding whitespace character(s); trimmed. Re-enter it without them.", len(v) - len(core))
        return core

    def validate_startup(self) -> list[str]:
        problems = []
        if self.environment == "production":
            if self.jwt_secret_key.startswith("dev-insecure"):
                problems.append("JWT_SECRET_KEY must be set in production")
            if self.database_url.startswith("sqlite"):
                problems.append("DATABASE_URL should point to PostgreSQL in production")
        return problems


class ConfigError(RuntimeError):
    """Invalid configuration. Carries field names and our own messages only, never the rejected value."""


@lru_cache
def get_settings() -> Settings:
    try:
        return Settings()
    except ValidationError as e:
        # ValidationError.errors() keeps the raw input (could be a secret), so don't let it travel: summarise and drop it.
        problems = "; ".join(f"{'.'.join(str(x).upper() for x in err['loc'])}: {err['msg'].removeprefix('Value error, ')}" for err in e.errors())
        raise ConfigError(f"Invalid configuration: {problems}") from None
