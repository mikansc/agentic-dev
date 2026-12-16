# Contract: Endpoints HTTP do Simulador Local do GitHub (`/_mock/github`)

**Feature**: [spec.md](../spec.md) | **Research**: [research.md](../research.md)

## Montagem e Roteamento

- **Quando `AGENTIC_MOCK_GITHUB=false` (padrão)**: o sub-app **não é montado**. Qualquer requisição a `/_mock/github/*` cai no roteamento normal da aplicação (`404` na API ou fallback do SPA), e `GitHubClient` comunica-se exclusivamente com `https://github.com/login/oauth` e `https://api.github.com`.
- **Quando `AGENTIC_MOCK_GITHUB=true`**:
  - **Acesso pelo navegador**: sub-app montado em `/_mock/github` na aplicação FastAPI principal (exposto também via proxy do Vite em dev). Excluído de `/openapi.json` (`openapi_url=None`).
  - **Acesso pelo `GitHubClient`**: chamadas `httpx` roteadas diretamente em memória via `httpx.ASGITransport(app=mock_app)` com `base_url="http://mock-github.local"`.

Os paths abaixo são relativos à raiz do `mock_app` (isto é, `/_mock/github<path>` quando acessados via navegador).

---

## 1. OAuth 2.0 (GitHub App User-to-Server)

### `GET /login/oauth/authorize`

Iniciado pelo redirecionamento de `GET /api/v1/auth/github/login`.

- **Query Parameters**:
  - `client_id` (obrigatório): string não vazia
  - `redirect_uri` (obrigatório): deve coincidir exatamente com `settings.github_redirect_uri` (`<AGENTIC_PUBLIC_URL>/api/v1/auth/github/callback`)
  - `state` (obrigatório): string não vazia
  - `code_challenge` (opcional): desafio PKCE base64url
  - `code_challenge_method` (opcional): `"S256"` quando `code_challenge` estiver presente
- **Respostas**:
  - `302 Found`: `Location: <redirect_uri>?code=gho_mock_code_<random>&state=<state>`
  - `400 Bad Request`: JSON `{"error": "invalid_request"}` se `redirect_uri` divergir de `settings.github_redirect_uri`, `state` estiver ausente ou `code_challenge_method` não for `"S256"`.

### `POST /login/oauth/access_token`

Consumido por `GitHubClient.exchange_code()` e `GitHubClient.refresh()` (`application/x-www-form-urlencoded`, header `Accept: application/json`).

- **Grant 1 — Troca de código (`code` presente)**:
  - Campos esperados: `client_id`, `client_secret`, `code`, `code_verifier`, `redirect_uri`.
  - Valida que `code` existe em `_pending_codes`, não expirou (TTL 10 min), remove-o (uso único), confere `redirect_uri` e valida `BASE64URL_NOPAD(SHA256(code_verifier)) == code_challenge` quando `code_challenge` foi enviado.
- **Grant 2 — Refresh token (`grant_type=refresh_token`)**:
  - Campos esperados: `client_id`, `client_secret`, `grant_type="refresh_token"`, `refresh_token`.
  - Valida que `refresh_token` é uma string não vazia (aceita tanto `ghr_mock_*` quanto um `ghr_*` real pré-existente em `github_authorizations`, evitando invalidar sessões/PATs já abertos ao ligar o simulador).
- **Respostas**:
  - `200 OK` (sucesso):
    ```json
    {
      "access_token": "ghu_mock_<random>",
      "expires_in": 28800,
      "refresh_token": "ghr_mock_<random>",
      "refresh_token_expires_in": 15897600,
      "token_type": "bearer",
      "scope": ""
    }
    ```
  - `200 OK` (código inválido/expirado, PKCE inválido ou refresh token inválido — segue convenção OAuth do GitHub):
    ```json
    {
      "error": "bad_verification_code"
    }
    ```

---

## 2. Autenticação dos Endpoints de API do Simulador

Todos os endpoints REST abaixo exigem header `Authorization: Bearer <token>` com `<token>` não vazio (aceitando tanto `ghu_mock_*` emitidos pelo simulador quanto um `ghu_*` real já armazenado em `github_authorizations` antes da ativação do simulador). Header ausente, esquema diferente de `Bearer` ou token vazio retornam `401 {"message": "Requires authentication"}`, exercitando `GitHubTokenRevokedError` quando aplicável.

---

## 3. Identidade do Usuário

### `GET /user`

- **Resposta `200 OK`**:
  ```json
  {
    "id": 4242,
    "login": "octocat",
    "name": "Mona Lisa",
    "avatar_url": null
  }
  ```
  *(Valores derivados do usuário alvo no banco conforme [data-model.md](../data-model.md)).*

### `GET /user/emails`

- **Query Parameters**: `per_page` (opcional, ignorado/aceito).
- **Resposta `200 OK`**:
  ```json
  [
    {
      "email": "you@example.com",
      "verified": true,
      "primary": true
    }
  ]
  ```

---

## 4. Instalações, Repositórios, Labels e Issues

### `GET /user/installations`

- **Query Parameters**: `page` (default `1`), `per_page` (default `100`).
- **Resposta `200 OK`**: lista paginada de instalações. Sem `installations` no fixture, retorna uma organização padrão:
  ```json
  {
    "total_count": 1,
    "installations": [
      {
        "id": 1,
        "account": {"login": "mock-org", "avatar_url": null, "type": "Organization"},
        "target_type": "Organization",
        "repository_selection": "all",
        "permissions": {
          "administration": "write",
          "contents": "write",
          "issues": "read",
          "metadata": "read"
        }
      }
    ]
  }
  ```
  Com `installations` no fixture (`AGENTIC_MOCK_GITHUB_FIXTURE`), cada entrada vira uma instalação com:
  - `id`: inteiro positivo informado ou posição 1-based no fixture;
  - `account.login`, `account.avatar_url` e `account.type = target_type`;
  - `target_type`: `"Organization"` (padrão) ou `"User"`;
  - `repository_selection`: `"all"` (padrão) ou `"selected"`;
  - `permissions`: objeto opcional; quando omitido no fixture, a chave também é omitida da resposta.
  `total_count` é o total de instalações configuradas e `page`/`per_page` paginam a lista.

### `GET /user/installations/{installation_id}/repositories`

- **Query Parameters**: `page` (default `1`), `per_page` (default `100`).
- **Resposta `200 OK`**:
  ```json
  {
    "total_count": 1,
    "repositories": [
      {
        "full_name": "acme/webapp",
        "html_url": "https://github.com/acme/webapp",
        "default_branch": "main",
        "private": false,
        "owner": { "login": "acme" }
      }
    ]
  }
  ```
  Ordenados por `full_name.lower()` e paginados por `(page, per_page)`.

### `GET /repos/{owner}/{repo}`

- **Validação**: se `owner` ou `repo` não corresponderem a `[A-Za-z0-9_.-]+`, responde `404 {"message": "Not Found"}`.
- **Resposta `200 OK`**:
  ```json
  {
    "full_name": "acme/webapp",
    "html_url": "https://github.com/acme/webapp",
    "default_branch": "main",
    "private": false,
    "owner": { "login": "acme" }
  }
  ```

### `GET /repos/{owner}/{repo}/labels`

- **Query Parameters**: `page` (default `1`), `per_page` (default `100`).
- **Resposta `200 OK`**: lista JSON pura `[{"name": "bug"}, ...]` paginada (ou `[]` quando não houver labels configurados no fixture para `{owner}/{repo}`).

### `GET /search/issues`

- **Query Parameters**:
  - `q`: string gerada por `github_issues.build_query()`, contendo `repo:<owner>/<repo> is:issue is:open`, opcionalmente `"<termo>" in:title` e `label:"<l1>","<l2>"`.
  - `sort`: `"created"`
  - `order`: `"desc"` (default) ou `"asc"`
  - `per_page`: default `30`
  - `page`: default `1`
- **Comportamento**:
  - Extrai `repo:<owner>/<repo>`, termo de título (case-insensitive substring em `title`) e todos os labels exigidos (AND lógico case-insensitive, espelhando o GitHub Search).
  - Ordena os itens do fixture por `(created_at, number)` na direção `order` e aplica paginação `(page, per_page)`.
- **Resposta `200 OK`**:
  ```json
  {
    "total_count": 0,
    "incomplete_results": false,
    "items": []
  }
  ```
  Quando houver itens no fixture, cada elemento em `items` contém `number`, `title`, `html_url`, `labels` (`[{"name": "..."}]`), `created_at`, `comments` e `body`.
