from functools import lru_cache
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

# libpq query parameters asyncpg does not accept as keyword arguments.
_LIBPQ_ONLY_PARAMS = {"channel_binding", "options", "target_session_attrs"}


def normalize_database_url(url: str) -> str:
    """Accepts plain libpq URLs (as Neon, Render and others hand them out) and adapts them to asyncpg."""
    parts = urlsplit(url)
    scheme = parts.scheme
    if scheme in ("postgres", "postgresql"):
        scheme = "postgresql+asyncpg"
    if scheme != "postgresql+asyncpg":
        return url
    query = []
    for key, value in parse_qsl(parts.query, keep_blank_values=True):
        if key == "sslmode":
            key = "ssl"
        if key not in _LIBPQ_ONLY_PARAMS:
            query.append((key, value))
    return urlunsplit((scheme, parts.netloc, parts.path, urlencode(query), parts.fragment))


class Settings(BaseSettings):
    """Central configuration, loaded from environment variables prefixed with AGENTIC_."""

    model_config = SettingsConfigDict(env_prefix="AGENTIC_", env_file=".env", extra="ignore")

    app_name: str = "Agentic Dev Control Plane"
    database_url: str = "postgresql+asyncpg://agentic:agentic@localhost:5432/agentic_dev"
    database_echo: bool = False
    # A runner that sends no message (heartbeat or otherwise) within this window is considered gone.
    heartbeat_timeout_seconds: float = 30.0
    heartbeat_check_interval_seconds: float = 5.0
    cors_origins: list[str] = ["http://localhost:5173"]
    # When both are set, every route except /health and /ws/runners requires HTTP basic auth.
    basic_auth_user: str | None = None
    basic_auth_password: str | None = None
    # Login names treated as administrators; empty means nobody is (FR-024).
    admin_users: list[str] = []
    # Current user name when basic auth is off.
    local_username: str = "local"
    # Directory with the built frontend (frontend/dist); served at / when set.
    static_dir: str | None = None
    # Serves the MCP server over HTTP at /mcp, authenticated with personal access tokens (feature 011).
    mcp_http_enabled: bool = True
    # Host header values accepted at /mcp (e.g. ["my-app.onrender.com"]); empty turns off the MCP SDK's
    # DNS rebinding protection, which only guards unauthenticated local servers (research R6).
    mcp_allowed_hosts: list[str] = []

    @field_validator("database_url")
    @classmethod
    def _normalize_database_url(cls, value: str) -> str:
        return normalize_database_url(value)


@lru_cache
def get_settings() -> Settings:
    return Settings()
