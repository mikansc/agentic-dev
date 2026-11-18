"""The runner's home (`~/.agentic-runner`) and its `config.toml`, written by `setup` (D7, D8).

The file holds the token, so it is written atomically (temporary file + `os.replace`) with mode 0600
inside a 0700 home. The token is checked with GET /api/v1/runner/whoami before anything is written.
Standard library only: `tomllib` reads, the few string values are written as TOML basic strings, and
`urllib` does the single HTTP call (D9).
"""

import json
import os
import tempfile
import tomllib
import urllib.error
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from urllib.parse import urlparse, urlunparse

HOME_ENV = "AGENTIC_RUNNER_HOME"
CONFIG_FILE = "config.toml"
# Markers of the clones in progress, under the runner home: a restarted runner cleans what a crash left (D7).
CLONES_DIR = "clones"
WHOAMI_PATH = "/api/v1/runner/whoami"
RUNNER_WS_PATH = "/ws/runners"
DEFAULT_SERVER_URL = "http://localhost:8000"
VALIDATION_TIMEOUT_SECONDS = 10.0

# Why the backend refused the token (`code` of GET /runner/whoami), as `setup` tells the user.
REFUSALS = {
    "token_invalid": "token inválido: ele não existe neste servidor. Confira se copiou o token inteiro.",
    "token_revoked": "token revogado. Gere um novo token de runner na tela de tokens.",
    "token_expired": "token expirado. Gere um novo token de runner na tela de tokens.",
    "token_scope_not_runner": "o token não tem o escopo runner. Gere um token com o escopo runner.",
    "user_inactive": "o usuário dono do token está desativado.",
}


class ConfigError(Exception):
    """`config.toml` exists but cannot be used."""


class TokenValidationError(Exception):
    """The token was not accepted; the message (in Portuguese) says why, without the token."""


@dataclass(frozen=True)
class RunnerConfig:
    server_url: str
    token: str
    root_dir: Path
    name: str


@dataclass(frozen=True)
class Whoami:
    github_login: str
    token_name: str
    token_prefix: str


def default_home() -> Path:
    """`AGENTIC_RUNNER_HOME`, else `~/.agentic-runner`."""
    return Path(os.environ.get(HOME_ENV) or Path.home() / ".agentic-runner").expanduser()


def config_path(home: Path) -> Path:
    return home / CONFIG_FILE


def clones_dir(home: Path) -> Path:
    """Folder of the markers of the clones in progress (D7): `<home>/clones`."""
    return home / CLONES_DIR


def ensure_home(home: Path) -> None:
    """Creates the home if needed and keeps it private (0700)."""
    home.mkdir(parents=True, exist_ok=True)
    home.chmod(0o700)


def load_config(home: Path) -> RunnerConfig | None:
    """The saved configuration, or None when `setup` never ran."""
    path = config_path(home)
    try:
        data = tomllib.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return None
    except (OSError, tomllib.TOMLDecodeError, UnicodeDecodeError) as exc:
        raise ConfigError(f"não foi possível ler {path}: {exc}") from exc
    values: dict[str, str] = {}
    for key in ("server_url", "token", "root_dir", "name"):
        value = data.get(key)
        if not isinstance(value, str) or not value:
            raise ConfigError(f"{path} não tem o campo {key}; rode `agentic-runner setup` de novo.")
        values[key] = value
    return RunnerConfig(values["server_url"], values["token"], Path(values["root_dir"]), values["name"])


def _toml_string(value: str) -> str:
    # A JSON string is a valid TOML basic string: same quotes and escapes (\" \\ \n \uXXXX).
    return json.dumps(value, ensure_ascii=False)


def save_config(home: Path, config: RunnerConfig) -> Path:
    """Writes `config.toml` atomically with mode 0600; a reader sees the old file or the new one, never half."""
    ensure_home(home)
    path = config_path(home)
    body = "".join(
        f"{key} = {_toml_string(value)}\n"
        for key, value in (
            ("server_url", config.server_url),
            ("token", config.token),
            ("root_dir", str(config.root_dir)),
            ("name", config.name),
        )
    )
    # mkstemp creates the file with 0600 already, so the token is never readable by others, even briefly.
    fd, tmp = tempfile.mkstemp(dir=home, prefix=".config.", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as file:
            file.write(body)
            file.flush()
            os.fsync(file.fileno())
        os.chmod(tmp, 0o600)
        os.replace(tmp, path)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise
    return path


def http_base_url(server_url: str) -> str:
    """The backend's HTTP base for a ws(s)/http(s) URL, without `/ws/runners`."""
    parsed = urlparse(server_url.strip())
    scheme = {"ws": "http", "wss": "https"}.get(parsed.scheme, parsed.scheme)
    path = parsed.path.rstrip("/")
    if path.endswith(RUNNER_WS_PATH):
        path = path[: -len(RUNNER_WS_PATH)]
    return urlunparse((scheme, parsed.netloc, path, "", "", ""))


def validate_server_url(server_url: str) -> str:
    """The URL without surrounding spaces and trailing slash; raises ValueError if it is not ws/wss/http/https."""
    value = server_url.strip().rstrip("/")
    parsed = urlparse(value)
    if parsed.scheme not in ("http", "https", "ws", "wss") or not parsed.netloc:
        raise ValueError("informe uma URL com http://, https://, ws:// ou wss://, por exemplo https://agentic.exemplo.com")
    return value


def validate_token(server_url: str, token: str, *, timeout: float = VALIDATION_TIMEOUT_SECONDS) -> Whoami:
    """Asks the backend who owns `token`; raises TokenValidationError with the reason when it is refused."""
    url = http_base_url(server_url) + WHOAMI_PATH
    request = urllib.request.Request(url, headers={"Authorization": f"Bearer {token}", "Accept": "application/json"})
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            body: Any = json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        raise TokenValidationError(_refusal(exc)) from None
    except (urllib.error.URLError, OSError) as exc:
        reason = getattr(exc, "reason", exc)
        raise TokenValidationError(f"backend inacessível em {http_base_url(server_url)} ({reason}).") from None
    except ValueError:
        raise TokenValidationError(f"resposta inválida de {url}: o endereço é mesmo do Agentic Dev?") from None
    if not isinstance(body, dict):
        raise TokenValidationError(f"resposta inválida de {url}: o endereço é mesmo do Agentic Dev?")
    return Whoami(
        github_login=str(body.get("github_login", "")),
        token_name=str(body.get("token_name", "")),
        token_prefix=str(body.get("token_prefix", "")),
    )


def _refusal(error: urllib.error.HTTPError) -> str:
    try:
        code = json.loads(error.read().decode("utf-8")).get("code")
    except (ValueError, AttributeError, OSError):
        code = None
    if code in REFUSALS:
        return REFUSALS[code]
    if error.code == 404:
        return "o servidor não tem a rota de validação do runner: atualize o backend do Agentic Dev."
    return f"o servidor recusou a validação (HTTP {error.code})."
