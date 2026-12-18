from functools import lru_cache
from typing import Self
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from cryptography.fernet import Fernet
from pydantic import field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

_LOOPBACK_HOSTS = frozenset({"localhost", "127.0.0.1", "::1"})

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
    # How long a card job stays reserved when its runner's session is lost (v15, runner disconnections):
    # a machine that reconnects within this window and claims the job keeps running it. 0 disables the
    # grace and restores the pre-v15 behavior (fail the card immediately); older runners never get it.
    runner_reconnect_grace_seconds: float = 180.0
    # v15 auto-resume: when a machine reconnects, the owner's cards left `runner_disconnected` within the
    # recency window go back to the queue automatically, at most this many times per card. 0 disables it.
    runner_auto_resume_max_attempts: int = 3
    runner_auto_resume_window_hours: float = 24.0
    cors_origins: list[str] = []
    # Public address of the instance (https://x.onrender.com, http://localhost:5173 in dev): builds the GitHub
    # callback URL, turns on Secure cookies when https and is the origin accepted for cookie writes (ADR-0009).
    public_url: str
    # Created as the first administrator when no admin exists; ignored afterwards (FR-005).
    root_admin_email: str
    # The GitHub App users sign in with (research R1). No private key: only user-to-server tokens are used.
    github_client_id: str
    github_client_secret: str
    github_app_slug: str
    # Fernet key for stored GitHub tokens and the OAuth flow cookie (research R3, R6).
    token_encryption_key: str
    # Directory with the built frontend (frontend/dist); served at / when set.
    static_dir: str | None = None
    # Serves the MCP server over HTTP at /mcp, authenticated with personal access tokens (feature 011).
    mcp_http_enabled: bool = True
    # Host header values accepted at /mcp (e.g. ["my-app.onrender.com"]); empty turns off the MCP SDK's
    # DNS rebinding protection, which only guards unauthenticated local servers (research R6).
    mcp_allowed_hosts: list[str] = []
    # Serves the API docs: /openapi.json, Swagger UI at /docs and ReDoc at /redoc (#154). Off, all three 404.
    openapi_enabled: bool = True
    # The API docs ask for the session or a token, like /api/v1 (e.g. in production); open by default.
    openapi_requires_login: bool = False
    # Local-only GitHub OAuth & API simulator at /_mock/github (feature 036, ADR-0023); refused outside loopback.
    mock_github: bool = False
    mock_github_email: str | None = None
    mock_github_fixture: str | None = None

    @field_validator("database_url")
    @classmethod
    def _normalize_database_url(cls, value: str) -> str:
        return normalize_database_url(value)

    @field_validator("public_url")
    @classmethod
    def _check_public_url(cls, value: str) -> str:
        value = value.strip().rstrip("/")
        parts = urlsplit(value)
        if parts.scheme not in ("http", "https") or not parts.netloc:
            raise ValueError("public_url must be an http(s) URL such as https://my-app.onrender.com")
        return value

    @field_validator("root_admin_email")
    @classmethod
    def _normalize_root_email(cls, value: str) -> str:
        value = value.strip().lower()
        if "@" not in value:
            raise ValueError("root_admin_email must be an email address")
        return value

    @field_validator("token_encryption_key")
    @classmethod
    def _check_fernet_key(cls, value: str) -> str:
        try:
            Fernet(value.encode())
        except (ValueError, TypeError) as exc:
            raise ValueError(
                "token_encryption_key must be a Fernet key "
                '(python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())")'
            ) from exc
        return value

    @field_validator("mock_github_email", mode="before")
    @classmethod
    def _normalize_mock_email(cls, value: object) -> object:
        if value is None:
            return None
        if isinstance(value, str):
            cleaned = value.strip().lower()
            if not cleaned:
                return None
            if "@" not in cleaned:
                raise ValueError("mock_github_email must be an email address")
            return cleaned
        return value

    @field_validator("mock_github_fixture", mode="before")
    @classmethod
    def _normalize_mock_fixture(cls, value: object) -> object:
        if isinstance(value, str):
            cleaned = value.strip()
            return cleaned or None
        return value

    @model_validator(mode="after")
    def _check_mock_github(self) -> Self:
        if not self.mock_github:
            return self
        host = urlsplit(self.public_url).hostname
        if host not in _LOOPBACK_HOSTS:
            raise ValueError("mock_github can only be enabled when public_url points to localhost, 127.0.0.1 or ::1")
        if self.mock_github_fixture is not None:
            from app.services.mock_github import parse_mock_fixture_file

            parse_mock_fixture_file(self.mock_github_fixture)
        return self

    @property
    def public_origin(self) -> str:
        parts = urlsplit(self.public_url)
        return f"{parts.scheme}://{parts.netloc}"

    @property
    def cookie_secure(self) -> bool:
        return self.public_url.startswith("https://")

    @property
    def allowed_origins(self) -> frozenset[str]:
        """Origins accepted on writes authenticated by the session cookie (FR-017)."""
        return frozenset({self.public_origin, *(origin.rstrip("/") for origin in self.cors_origins)})

    @property
    def github_redirect_uri(self) -> str:
        return f"{self.public_url}/api/v1/auth/github/callback"


@lru_cache
def get_settings() -> Settings:
    return Settings()
