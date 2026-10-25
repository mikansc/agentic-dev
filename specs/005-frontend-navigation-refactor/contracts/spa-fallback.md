# Contract: Fallback de SPA no servidor

**Feature**: `005-frontend-navigation-refactor`

Vale quando o backend serve o frontend compilado (`AGENTIC_STATIC_DIR` definido, como no deploy Docker/Render). No desenvolvimento, o Vite dev server já faz o fallback.

## Regras

Para uma requisição que não casou com nenhuma rota da API nem do WebSocket:

| Condição | Resposta |
|---|---|
| Arquivo existe em `static_dir` | o arquivo (comportamento atual) |
| `GET`/`HEAD` sem arquivo, cujo caminho **não** começa com `api/`, `ws/`, `health`, `docs`, `redoc` ou `openapi.json`, e cujo último segmento **não** tem extensão (`.`) | `200` com `index.html` (`text/html`) |
| Qualquer outro caso (ex.: `/assets/x.js` inexistente, `/api/v1/naoexiste`, métodos que não sejam GET/HEAD) | `404`, como hoje |

- O `BasicAuthMiddleware`, quando configurado, continua sendo aplicado antes. Deep links sem credenciais recebem `401`.
- As rotas da API e do WebSocket continuam tendo precedência, e o mount de estáticos segue registrado por último.

## Casos de teste (`backend/tests/test_hosting.py`)

1. `GET /projects/abc/board` com auth → `200` e corpo de `index.html`.
2. `GET /projects/abc/deliveries/archive` com auth → `200` e `index.html`.
3. `GET /projects/abc/board` sem auth → `401` (quando basic auth está ativo).
4. `GET /assets/inexistente.js` → `404`.
5. `GET /api/v1/naoexiste` → `404` com corpo JSON da API (não HTML).
6. `GET /` → `index.html` (sem regressão).
7. `POST /projects/abc/board` → não devolve `index.html`.
