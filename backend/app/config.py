from functools import lru_cache

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    DATABASE_URL: str = "sqlite:///./twiggy.db"
    GEMINI_API_KEY: str = ""
    EVAL_TOKEN_ENABLED: bool = True
    SIM_SCALE: float = 1.0
    PORT: int = 8000
    PUBLIC_BASE_URL: str = "http://localhost:8000"
    MCP_INTERNAL_URL: str = ""  # defaults to http://127.0.0.1:{PORT}/mcp
    MODEL_TEXT: str = "gemini-3.5-flash-lite"
    MODEL_FALLBACK: str = ""  # used for the rest of the hour when MODEL_TEXT's daily free quota is spent
    MODEL_LIVE: str = ""
    CORS_ORIGINS: str = "http://localhost:3000"
    INIT_DB: bool = True  # create tables + seed on startup
    RUN_BACKGROUND: bool = True  # order-status ticker
    TRUSTED_PROXY_HOPS: int = 1  # proxies in front of us that append to X-Forwarded-For
    CLIENT_IP_HEADER: str = ""  # header the edge overwrites with the caller's IP (Render: cf-connecting-ip)

    @field_validator("DATABASE_URL")
    @classmethod
    def _driver(cls, v: str) -> str:
        v = v.strip()
        for prefix in ("postgresql://", "postgres://"):
            if v.startswith(prefix):
                return "postgresql+psycopg://" + v[len(prefix):]
        return v

    @property
    def mcp_internal_url(self) -> str:
        return self.MCP_INTERNAL_URL or f"http://127.0.0.1:{self.PORT}/mcp"

    @property
    def cors_origins(self) -> list[str]:
        return [o.strip() for o in self.CORS_ORIGINS.split(",") if o.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()
