from functools import lru_cache
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=(".env", "../.env"), extra="ignore")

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
    agent_max_iterations: int = 8
    agent_max_tokens: int = 1024
    agent_history_full_turns: int = 3
    price_input_per_mtok: float = 1.0
    price_output_per_mtok: float = 5.0
    price_cache_read_per_mtok: float = 0.1
    price_cache_write_per_mtok: float = 1.25

    def validate_startup(self) -> list[str]:
        problems = []
        if self.environment == "production":
            if self.jwt_secret_key.startswith("dev-insecure"):
                problems.append("JWT_SECRET_KEY must be set in production")
            if self.database_url.startswith("sqlite"):
                problems.append("DATABASE_URL should point to PostgreSQL in production")
        return problems


@lru_cache
def get_settings() -> Settings:
    return Settings()
