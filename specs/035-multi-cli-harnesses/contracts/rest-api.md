# REST API Contract: Suporte Extensível a Múltiplos Harnesses CLI

**Feature**: `035-multi-cli-harnesses` | **Date**: 2026-12-01

Todos os endpoints residem sob `/api/v1` e mantêm a autenticação e o envelope de erro padrão da plataforma (`{"detail": ..., "code": ..., "errors": [...]}`).

---

## 1. Novo Endpoint: `GET /api/v1/harnesses`

Retorna a lista ordenada de harnesses pré-cadastrados em código na plataforma, servindo como fonte única de metadados e regras de validação para o Frontend (FR-001, FR-002, FR-003).

- **Autenticação**: Qualquer usuário autenticado (`CurrentUserDep`), mesmo nível de `GET /api/v1/models`.
- **Resposta `200 OK`**:

```json
[
  {
    "id": "claude",
    "label": "CLI Claude + Plataforma",
    "description": "Compatível com agentes CLI no Runner (perfil Anthropic opcional ou login local) e com chamadas estruturadas da plataforma.",
    "kind": "cli",
    "profile_policy": "optional",
    "allowed_providers": ["anthropic"],
    "supports_structured_output": true
  },
  {
    "id": "agy",
    "label": "CLI Antigravity (agy)",
    "description": "Compatível com agentes CLI no Runner usando o login local da ferramenta agy.",
    "kind": "cli",
    "profile_policy": "none",
    "allowed_providers": [],
    "supports_structured_output": false
  },
  {
    "id": "litellm",
    "label": "Exclusivo da Plataforma (API)",
    "description": "Exclusivo para chamadas diretas da plataforma; exige perfil de provedor e não aparece nos agentes CLI.",
    "kind": "api",
    "profile_policy": "required",
    "allowed_providers": null,
    "supports_structured_output": true
  }
]
```

### Semântica dos campos
- `kind`: `"cli"` (executável no Runner e selecionável em Agentes) ou `"api"` (somente backend).
- `profile_policy`:
  - `"none"`: não aceita `provider_profile_id` (sempre `null`).
  - `"optional"`: aceita `null` (login local) ou um perfil compatível com `allowed_providers`.
  - `"required"`: exige um perfil compatível com `allowed_providers`.
- `allowed_providers`: lista de `ProviderKind` permitidos, `[]` quando `profile_policy == "none"`, ou `null` quando todos os provedores cadastráveis são permitidos.
- `supports_structured_output`: indica se modelos desse harness (quando têm `provider_profile_id`) podem ser escolhidos em `AppSettings.structured_output_model_id` e testados em `POST /api/v1/settings/structured-output/test`.

---

## 2. Alterações em `/api/v1/models`

### `POST /api/v1/models`
- `harness`: aceita qualquer `id` presente em `HARNESS_REGISTRY` (`"claude"`, `"agy"`, `"litellm"`). Default: `"claude"`.
- **Validações**:
  - `409 Conflict` se `title` já existir no catálogo.
  - `409 Conflict` se o par `(harness, identifier)` já existir no catálogo (o mesmo `identifier` em outro `harness` é **permitido** — FR-004).
  - `422 Unprocessable Entity` se:
    - `profile_policy == "none"` e `provider_profile_id != null` (`msg: "this harness does not accept a provider profile"`).
    - `profile_policy == "required"` e `provider_profile_id == null` (`msg: "provider profile is required for this harness"`).
    - `provider_profile_id != null` e `profile.provider` não estiver em `allowed_providers` (`msg: "provider profile is incompatible with this harness"`).

### `PATCH /api/v1/models/{model_id}`
- `harness` continua imutável (não aceito no body `ModelUpdate`, `extra="forbid"`).
- Alterar `identifier` valida unicidade apenas dentro de `(entry.harness, new_identifier)`.
- Alterar `provider_profile_id` aplica a mesma regra declarativa de `HARNESS_REGISTRY[entry.harness]`.

### `GET /api/v1/models` e `ModelRef`
- `CatalogModel` (`ModelRead`) já inclui `harness: ModelHarness`.
- `ModelRef` (embutido em `AgentRead.model` e `AgentSummary.model`) passa a incluir `harness: ModelHarness` (aditivo, retrocompatível) para permitir exibir o badge do harness no catálogo/formulário de agentes sem join extra no cliente.

---

## 3. Alterações em `/api/v1/projects/{project_id}/agents`

### `POST` e `PATCH`
- `model_id`: aceita `null` ou qualquer `ModelCatalogEntry` cuja `HarnessSpec.kind == "cli"` (ex.: `claude` e `agy`).
- Modelos com `kind == "api"` (`litellm`) continuam recusados com `422 Unprocessable Entity` (`"Incompatible model harness"`).
- **Não** exige que haja um Runner online com aquele harness no momento do cadastro/edição (FR-005).

---

## 4. Alterações em `/api/v1/runners/me`

### `GET /api/v1/runners/me`
- Cada item `RunnerRead` em `runners` ganha o campo aditivo `harnesses: list[str]`:

```json
{
  "runners": [
    {
      "id": "...",
      "name": "macbook-pro",
      "online": true,
      "version": "0.10.0",
      "last_seen_at": "2026-12-01T12:00:00Z",
      "projects": [{"id": "...", "name": "agentic-dev"}],
      "max_parallel": 2,
      "active_jobs": 0,
      "harnesses": ["agy", "claude"]
    }
  ]
}
```

- Para runners v9 conectados ou registros legados sem `harnesses` em `system_info`, o backend retorna `["claude"]`.

---

## 5. Alterações em `/api/v1/settings` e `/api/v1/provider-profiles`

- **`PATCH /api/v1/settings`** (`structured_output_model_id`):
  - Valida `HARNESS_REGISTRY[entry.harness].supports_structured_output is True` além de `entry.provider_profile_id is not None`; recusa com `422` caso contrário.
- **`POST /api/v1/settings/structured-output/test`**:
  - Recusa com `422` se o modelo alvo pertencer a um harness com `supports_structured_output == False`.
- **`PATCH /api/v1/provider-profiles/{profile_id}`**:
  - Ao alterar `provider`, verifica todos os modelos vinculados cujo `HarnessSpec.allowed_providers is not None` e rejeita com `409 Conflict` se o novo `provider` violar a restrição de qualquer um desses harnesses.

---

## 6. Erro de Harness Ausente no Despacho

Quando um despacho falha por ausência de harness em todas as máquinas online do usuário (FR-010):
- Mensagem legível em PT-BR (padronizada em `backend/app/services/harnesses.py`):
  - 1 harness ausente: `"Nenhum runner online possui o harness CLI '<harness>'. Instale a ferramenta na sua máquina e clique em 'Verificar agora' (ou reinicie o runner)."`
  - Múltiplos harnesses ausentes: `"Nenhum runner online possui os harnesses CLI necessários: <h1, h2>. Instale as ferramentas na sua máquina e clique em 'Verificar agora' (ou reinicie o runner)."`
- Para cards: gravado em `TaskCard.last_error` com `TaskCard.status = "failed"` e transmitido via `CARD_UPDATED`.
- Para épicos (`generate_cards`): gravado em `Epic.prepare_error` com `Epic.status = "prepare_failed"` e transmitido via `EPIC_UPDATED`.
- Para Discover: gravado em `DiscoverTurn.error` + `DiscoverMessage(kind="error")` com `DiscoverTurn.status = "failed"` e transmitido via `DISCOVER_UPDATED`.
