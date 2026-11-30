# REST API Contracts: Recuperação e Normalização de Saídas Estruturadas

Base path: `/api/v1` | Autenticação: cookie de sessão ou Bearer PAT (`settings.manage` onde indicado).

---

## 1. Perfis de Provedor (`/provider-profiles`, requer `settings.manage`)

### `POST /provider-profiles` e `PATCH /provider-profiles/{profile_id}`

**Request (`ProviderProfileCreate`)**:
```json
{
  "name": "Gemini Cloud",
  "provider": "gemini",
  "base_url": null,
  "token": "AIza..."
}
```
- `provider`: `"anthropic"` (default se omitido na criação) | `"openai"` | `"gemini"` | `"deepseek"` | `"openrouter"` | `"ollama"` | `"openai_compatible"`.
- `base_url`: `string | null` (omitido ou string vazia/em branco normaliza para `null`).
  - Opcional para `anthropic`, `openai`, `gemini`, `deepseek`, `openrouter`.
  - **Obrigatória (`422`)** para `ollama` e `openai_compatible`.
- `PATCH /provider-profiles/{profile_id}`:
  - `base_url: ""` ou `base_url: null` limpa a URL base quando o `provider` efetivo permitir URL opcional (`422` se `ollama` ou `openai_compatible`).
  - Se o perfil possui modelos vinculados com `harness == "claude"` e o `provider` está sendo alterado de `"anthropic"` para qualquer outro valor: retorna **`409 Conflict`** com `code: "provider_profile_claude_models"` e `models: [{id, title, identifier}]`.

**Response (`ProviderProfileRead`)**:
```json
{
  "id": "b6c3...",
  "name": "Gemini Cloud",
  "provider": "gemini",
  "base_url": null,
  "token_configured": true,
  "created_at": "2026-11-28T09:00:00Z",
  "updated_at": "2026-11-28T09:00:00Z"
}
```

---

## 2. Catálogo de Modelos (`/models`)

### `POST /models` (requer `settings.manage`)
```json
{
  "title": "Gemini 2.5 Flash (Normalizador)",
  "identifier": "gemini-2.5-flash",
  "harness": "litellm",
  "instructor_mode": "auto",
  "provider_profile_id": "b6c3...",
  "input_price_per_mtok": "0.150000",
  "output_price_per_mtok": "0.600000"
}
```
- `harness`: `"claude"` (default) | `"litellm"`.
  - Se `"claude"`: `provider_profile_id` deve ser `null` ou apontar para perfil com `provider == "anthropic"` (`422` caso contrário).
  - Se `"litellm"`: `provider_profile_id` é obrigatório (`422` se `null`).
- `instructor_mode`: `"auto"` (default) | `"tools"` | `"json"` | `"md_json"`.

### `PATCH /models/{model_id}` (requer `settings.manage`)
- Aceita `title`, `identifier`, `instructor_mode`, `provider_profile_id`, `input_price_per_mtok`, `output_price_per_mtok`.
- **`harness` é somente leitura após a criação**: enviar `harness` diferente do salvo retorna `422` (`extra="forbid"` / imutável).
- Se `provider_profile_id` for limpo (`null`):
  - Recusa com `422` se `entry.harness == "litellm"`.
  - Recusa com **`409 Conflict`** (`code: "model_used_in_settings"`) se `app_settings.structured_output_model_id == model_id`.

### `GET /models` (autenticado)
**Response (`list[ModelRead]`)**:
```json
[
  {
    "id": "9f12...",
    "title": "Gemini 2.5 Flash (Normalizador)",
    "identifier": "gemini-2.5-flash",
    "harness": "litellm",
    "instructor_mode": "auto",
    "provider_profile_id": "b6c3...",
    "provider_profile_name": "Gemini Cloud",
    "input_price_per_mtok": "0.150000",
    "output_price_per_mtok": "0.600000",
    "usage_count": 0,
    "used_in_settings": true,
    "created_at": "2026-11-28T09:00:00Z",
    "updated_at": "2026-11-28T09:00:00Z"
  }
]
```
- Nota de privacidade mantida: `provider_profile_name` é público apenas pelo nome; `base_url` e `token` permanecem atrás de `settings.manage`.

### `GET /models/{model_id}/usage` e `DELETE /models/{model_id}` (requer `settings.manage`)
- `GET /models/{model_id}/usage` continua retornando a lista de `ModelUsage` (agentes afetados), e `ModelRead.used_in_settings` (ou metadado em `409 ModelInUseError`: `usages: [...]`, `used_in_settings: bool`) informa se o modelo também está selecionado como padrão nas Configurações da Instância.
- `DELETE /models/{model_id}`: quando `len(usages) > 0` **ou** `used_in_settings == True`, exige query param `?confirm_title=<título exato>` (retornando `409` com `usages` e `used_in_settings` quando omitido). Ao confirmar, limpa `Agent.model_id = None` (`version += 1`) e `AppSettings.structured_output_model_id = None` na mesma transação.

---

## 3. Agentes de Projeto (`/projects/{project_id}/agents`)

- `POST /projects/{project_id}/agents` e `PATCH /projects/{project_id}/agents/{agent_id}`:
  - Se `model_id` apontar para um `ModelCatalogEntry` com `harness != "claude"`, retorna **`422 Unprocessable Entity`** em `body.model_id` (`"model harness is not compatible with CLI agents"`).

---

## 4. Configurações da Instância e Diagnóstico (`/settings`)

### `GET /settings` (autenticado) e `PUT /settings` (requer `settings.manage`)

**Request (`PUT /settings`, `AppSettingsUpdate`)**:
```json
{
  "instance_name": "Agentic Dev",
  "new_project_auto_advance": {
    "backlog": false,
    "todo": false,
    "doing": true,
    "review": false,
    "staging": false
  },
  "structured_output_model_id": "9f12..."
}
```
- `structured_output_model_id`: `UUID | null` (opcional; `null` desativa o modelo global, mantendo o fallback por modelo do agente).
- Validação (`422`): se não nulo, deve existir em `model_catalog` e ter `provider_profile_id != null`.

**Response (`AppSettingsRead`)**:
```json
{
  "instance_name": "Agentic Dev",
  "new_project_auto_advance": {
    "backlog": false,
    "todo": false,
    "doing": true,
    "review": false,
    "staging": false
  },
  "structured_output_model_id": "9f12...",
  "structured_output_model": {
    "id": "9f12...",
    "title": "Gemini 2.5 Flash (Normalizador)",
    "identifier": "gemini-2.5-flash"
  }
}
```

### `POST /settings/reset` (requer `settings.manage`)
- Restaura `instance_name = None`, `new_project_auto_advance = {}` e **`structured_output_model_id = None`**, retornando `AppSettingsRead`.

### `POST /settings/structured-output/test` (requer `settings.manage`) *(NOVO)*
Executa uma extração estruturada real de diagnóstico sobre o modelo informado, sem gravar `UsageRecord`.

**Request (`StructuredOutputTestRequest`)**:
```json
{
  "model_id": "9f12..."
}
```
- `404` se `model_id` não existir; `422` se o modelo não possuir `provider_profile_id`.

**Response (`200 OK`, `StructuredOutputTestResult`)**:
```json
{
  "ok": true,
  "provider": "gemini",
  "model_identifier": "gemini-2.5-flash",
  "effective_mode": "json",
  "latency_ms": 482,
  "input_tokens": 94,
  "output_tokens": 18,
  "error": null
}
```
Quando a chamada ao provedor falha (timeout, credencial inválida, modelo incompatível com o modo): retorna `200 OK` com `ok: false`, `error: "<motivo com token redigido>"` e `latency_ms` medido.

---

## 5. Painel de Consumo (`/usage` e `/projects/{id}/usage`)

- O parâmetro de filtro `source` passa a aceitar `"card" | "epic" | "discover" | "backend"`.
- Em `/projects/{id}/usage/calls`, registros de normalização aparecem com `source: "backend"`, `stage_kind: "structured_fallback"`, `stage_label: "Normalização estruturada"` e `agent_name: "Normalização estruturada"`.
