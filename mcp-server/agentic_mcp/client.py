"""Thin HTTP client for /api/v1 that turns every failure into a stable error category (research R9)."""

import json
import logging
from collections.abc import Callable, Collection
from typing import Any, Literal

import httpx
from mcp.server.mcpserver.exceptions import ToolError as McpToolError

from agentic_mcp.config import Settings
from agentic_mcp.results import sanitize

logger = logging.getLogger(__name__)

Categoria = Literal["nao_encontrado", "validacao", "conflito", "sem_permissao", "nao_autenticado", "indisponivel"]

CATEGORY_BY_STATUS: dict[int, Categoria] = {
    400: "validacao",
    401: "nao_autenticado",
    403: "sem_permissao",
    404: "nao_encontrado",
    409: "conflito",
    422: "validacao",
}
# Locations FastAPI prefixes to field paths; the assistant only needs the field.
REQUEST_PARTS = frozenset({"body", "query", "path"})


class ToolError(McpToolError):
    """An operation failure the assistant can react to.

    The text is `"<categoria>: <mensagem>"` followed by a JSON line with
    `{categoria, code, status, detalhes}`; MCPServer returns it as an `isError` result.
    """

    def __init__(
        self,
        categoria: Categoria,
        mensagem: str,
        *,
        code: str | None = None,
        status: int | None = None,
        detalhes: dict[str, Any] | None = None,
    ) -> None:
        self.categoria = categoria
        self.mensagem = mensagem
        self.code = code
        self.status = status
        self.detalhes = detalhes or {}
        payload = {"categoria": categoria, "code": code, "status": status, "detalhes": self.detalhes}
        super().__init__(f"{categoria}: {mensagem}\n{json.dumps(payload, ensure_ascii=False, default=str)}")


def _field_errors(errors: list[Any]) -> list[dict[str, str]]:
    fields = []
    for error in errors:
        if not isinstance(error, dict):
            continue
        loc = [str(part) for part in error.get("loc", [])]
        if loc and loc[0] in REQUEST_PARTS:
            loc = loc[1:]
        fields.append({"campo": ".".join(loc), "regra": str(error.get("msg", ""))})
    return fields


def error_from_response(response: httpx.Response) -> ToolError:
    status = response.status_code
    categoria: Categoria = CATEGORY_BY_STATUS.get(status, "indisponivel")
    try:
        body = response.json()
    except ValueError:
        body = None
    if not isinstance(body, dict):
        text = response.text.strip() or response.reason_phrase
        return ToolError(categoria, text or f"HTTP {status}", status=status)
    detail = body.get("detail")
    code = body.get("code")
    extras = {key: value for key, value in body.items() if key not in ("detail", "code", "errors")}
    if isinstance(detail, list):
        # FastAPI request validation: detail is the list of field errors.
        campos = _field_errors(detail)
        mensagem = "Dados inválidos: " + "; ".join(f"{c['campo']}: {c['regra']}" for c in campos)
        return ToolError(categoria, mensagem, code=code, status=status, detalhes={**extras, "campos": campos})
    if isinstance(body.get("errors"), list):
        extras["campos"] = _field_errors(body["errors"])
    return ToolError(categoria, str(detail or f"HTTP {status}"), code=code, status=status, detalhes=extras)


def _without_none(data: dict[str, Any] | None, keep: Collection[str] = ()) -> dict[str, Any] | None:
    """Drops unset (None) values, except for the keys in `keep`, where null is meaningful."""
    if data is None:
        return None
    return {key: value for key, value in data.items() if value is not None or key in keep}


class ApiClient:
    """Calls `<url>/api/v1` as the owner of the personal access token.

    Over stdio the token comes from the environment; over HTTP (/mcp, feature 011) `token_provider`
    returns the token of the request being served, so one client serves every user.
    """

    def __init__(
        self,
        settings: Settings,
        *,
        transport: httpx.AsyncBaseTransport | None = None,
        token_provider: Callable[[], str | None] | None = None,
    ) -> None:
        self.settings = settings
        self._token_provider = token_provider
        self._http = httpx.AsyncClient(
            base_url=f"{settings.url or 'http://unconfigured.invalid'}/api/v1",
            timeout=settings.timeout,
            transport=transport,
        )

    def _token(self) -> str:
        if self._token_provider is not None:
            token = self._token_provider()
            if not token:
                raise ToolError("nao_autenticado", "a requisição não trouxe um token de acesso")
            return token
        missing = self.settings.missing
        if missing:
            raise ToolError(
                "nao_autenticado",
                f"configure {' e '.join(missing)} no cliente MCP (veja a seção \"Servidor MCP\" do README)",
                detalhes={"variaveis": missing},
            )
        assert self.settings.token is not None
        return self.settings.token

    async def aclose(self) -> None:
        await self._http.aclose()

    async def request(
        self,
        method: str,
        path: str,
        *,
        params: dict[str, Any] | None = None,
        json: dict[str, Any] | None = None,
        keep_null: Collection[str] = (),
    ) -> Any:
        headers = {"Authorization": f"Bearer {self._token()}"}
        try:
            response = await self._http.request(
                method, path, params=_without_none(params), json=_without_none(json, keep_null), headers=headers
            )
        except httpx.TimeoutException:
            logger.warning("%s %s timed out after %ss", method, path, self.settings.timeout)
            raise ToolError("indisponivel", f"o Agentic Dev não respondeu em {self.settings.timeout:g} s") from None
        except httpx.HTTPError as exc:
            logger.warning("%s %s failed: %s", method, path, type(exc).__name__)
            raise ToolError("indisponivel", f"não foi possível conectar ao Agentic Dev ({type(exc).__name__})") from None
        if response.is_error:
            error = error_from_response(response)
            log = logger.warning if response.status_code >= 500 else logger.info
            log("%s %s -> %s %s", method, path, response.status_code, error.code or "")
            raise error
        if response.status_code == 204 or not response.content:
            return None
        return sanitize(response.json())

    async def get(self, path: str, *, params: dict[str, Any] | None = None) -> Any:
        return await self.request("GET", path, params=params)

    async def post(self, path: str, *, json: dict[str, Any] | None = None) -> Any:
        return await self.request("POST", path, json=json)

    async def put(self, path: str, *, json: dict[str, Any] | None = None) -> Any:
        return await self.request("PUT", path, json=json)

    async def patch(self, path: str, *, json: dict[str, Any] | None = None, keep_null: Collection[str] = ()) -> Any:
        return await self.request("PATCH", path, json=json, keep_null=keep_null)

    async def delete(self, path: str, *, params: dict[str, Any] | None = None) -> Any:
        return await self.request("DELETE", path, params=params)
