"""Configuration from the environment the MCP client launches us with (research R12).

Never fails: a missing variable is reported by every operation as `nao_autenticado`, so the
assistant can tell the user what to configure instead of the server just failing to start.
"""

import os
from dataclasses import dataclass

DEFAULT_TIMEOUT = 15.0


@dataclass(frozen=True)
class Settings:
    # Base URL of the Agentic Dev instance, without /api/v1.
    url: str | None
    # Personal access token (agd_pat_…).
    token: str | None
    # Seconds per API call.
    timeout: float = DEFAULT_TIMEOUT

    @property
    def missing(self) -> list[str]:
        """Variables that still need to be configured."""
        return [name for name, value in (("AGENTIC_MCP_URL", self.url), ("AGENTIC_MCP_TOKEN", self.token)) if not value]

    @classmethod
    def from_env(cls) -> "Settings":
        url = os.environ.get("AGENTIC_MCP_URL", "").strip().rstrip("/") or None
        token = os.environ.get("AGENTIC_MCP_TOKEN", "").strip() or None
        try:
            timeout = float(os.environ.get("AGENTIC_MCP_TIMEOUT", "") or DEFAULT_TIMEOUT)
        except ValueError:
            timeout = DEFAULT_TIMEOUT
        return cls(url=url, token=token, timeout=timeout if timeout > 0 else DEFAULT_TIMEOUT)
