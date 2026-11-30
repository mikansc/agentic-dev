# Data Model: Recuperação e Normalização de Saídas Estruturadas Multi-Provedor

Feature: `034-structured-output-recovery` | Migração Alembic: `0030_structured_output_recovery` (`down_revision = "0029"`)

---

## 1. Novos Enums e Valores de Enum (`backend/app/models/enums.py`)

### `ProviderKind(StrEnum)` *(novo)*
Provedores aceitos no cadastro de `ProviderProfile` (`FR-009`, `Clarifications Q1`):
- `ANTHROPIC = "anthropic"` *(default; URL base opcional)*
- `OPENAI = "openai"` *(URL base opcional)*
- `GEMINI = "gemini"` *(URL base opcional)*
- `DEEPSEEK = "deepseek"` *(URL base opcional)*
- `OPENROUTER = "openrouter"` *(URL base opcional)*
- `OLLAMA = "ollama"` *(URL base obrigatória; roteado via `ollama_chat` no LiteLLM)*
- `OPENAI_COMPATIBLE = "openai_compatible"` *(URL base obrigatória; roteado via `openai` no LiteLLM)*

Constantes auxiliares:
- `CLOUD_DEFAULT_URL_PROVIDERS = frozenset({ANTHROPIC, OPENAI, GEMINI, DEEPSEEK, OPENROUTER})`
- `REQUIRED_URL_PROVIDERS = frozenset({OLLAMA, OPENAI_COMPATIBLE})`

### `ModelHarness(StrEnum)` *(novo)*
Tipos de uso no `ModelCatalogEntry` (`FR-010`, `FR-011`):
- `CLAUDE = "claude"` *(compatível com agentes da CLI `claude` e com normalização no `backend` quando possuir perfil)*
- `LITELLM = "litellm"` *(exclusivo para chamadas diretas da plataforma no `backend`; bloqueado em `Agent`)*

### `InstructorMode(StrEnum)` *(novo)*
Modos de extração estruturada por modelo (`FR-010`):
- `AUTO = "auto"` *(default)*
- `TOOLS = "tools"`
- `JSON = "json"`
- `MD_JSON = "md_json"`

### `UsageSource(StrEnum)` *(estendido)*
- Existentes: `CARD = "card"`, `EPIC = "epic"`, `DISCOVER = "discover"`
- Novo: `BACKEND = "backend"` *(chamadas diretas executadas pela plataforma, ex.: `structured_fallback`)*

---

## 2. Alterações em Tabelas Existentes (`0030_structured_output_recovery`)

### 2.1 `provider_profiles` (`ProviderProfile`)

| Coluna | Tipo | Null? | Default | Mudança na `0030` |
|---|---|---|---|---|
| `id` | `UUID` | Não | PK | Existente |
| `name` | `String(200)` | Não | Unique | Existente |
| `provider` | `String(40)` | **Não** | `'anthropic'` | **NOVA** (`server_default='anthropic'`; perfis atuais recebem `'anthropic'`) |
| `base_url` | `String(500)` | **Sim** | `None` | **ALTERADA** de `NOT NULL` para `NULL` |
| `token_encrypted` | `String(1000)` | Não | — | Existente (Fernet write-only) |
| `created_at` / `updated_at` | `DateTime(tz)` | Não | `now()` | Existentes |

**Regras de Validação e Integridade (`FR-009`, `Clarifications Q1/Q4`)**:
- Se `provider` estiver em `REQUIRED_URL_PROVIDERS` (`ollama`, `openai_compatible`), `base_url` é obrigatória (`422` se vazia/`None`).
- Se `provider` estiver em `CLOUD_DEFAULT_URL_PROVIDERS`, `base_url` vazia é normalizada para `None` (usa endpoint oficial padrão do LiteLLM); quando preenchida, passa por `validate_base_url` (`http(s)://`, host válido, sem credenciais embutidas).
- Na edição (`PATCH /provider-profiles/{id}`): se o perfil era `provider == "anthropic"` e o payload tentar mudar `provider` para outro valor enquanto existir qualquer `ModelCatalogEntry` vinculado com `harness == "claude"`, recusar com **`409 Conflict`** listando os modelos afetados.
- Em `agent_envs()`: se `profile.base_url` for `None` (caso de perfil `anthropic` usando a nuvem oficial da Anthropic), `agent_env` envia apenas `{"ANTHROPIC_AUTH_TOKEN": token}` (sem `ANTHROPIC_BASE_URL` vazia).

---

### 2.2 `model_catalog` (`ModelCatalogEntry`)

| Coluna | Tipo | Null? | Default | Mudança na `0030` |
|---|---|---|---|---|
| `id` | `UUID` | Não | PK | Existente |
| `title` | `String(200)` | Não | Unique | Existente |
| `identifier` | `String(200)` | Não | Unique | Existente |
| `harness` | `String(40)` | Não | `'claude'` | Existente (API passa a aceitar `'claude'` ou `'litellm'` na criação) |
| `instructor_mode` | `String(20)` | **Não** | `'auto'` | **NOVA** (`server_default='auto'`) |
| `provider_profile_id` | `UUID` | Sim | `None` | Existente (`FK provider_profiles.id ON DELETE RESTRICT`) |
| `input_price_per_mtok` | `Numeric(14,6)` | Sim | `None` | Existente |
| `output_price_per_mtok` | `Numeric(14,6)` | Sim | `None` | Existente |
| `created_at` / `updated_at` | `DateTime(tz)` | Não | `now()` | Existentes |

**Regras de Validação e Integridade (`FR-010`, `FR-011`, `FR-012`, `Clarifications Q2/Q4`)**:
- `harness` é **imutável após a criação** (`ModelUpdate` rejeita ou não aceita alteração de `harness`).
- Quando `harness == "claude"`: `provider_profile_id` pode ser `None` ou apontar para perfil com `provider == "anthropic"`; qualquer outro `provider` retorna `422`.
- Quando `harness == "litellm"`: `provider_profile_id` é **obrigatório** (`422` se `None`), aceitando qualquer um dos 7 provedores.
- Na edição (`PATCH /models/{id}`): tentar limpar `provider_profile_id = None` num modelo atualmente referenciado por `app_settings.structured_output_model_id` retorna **`409 Conflict`** (`FR-012`).
- Na exclusão (`DELETE /models/{id}`): o modelo é considerado **"em uso"** se tiver `Agent`s vinculados **ou** se `app_settings.structured_output_model_id == model.id`. Quando em uso, exige `confirm_title == model.title` e, na mesma transação sob lock (`with_for_update`), limpa os `Agent`s vinculados (`version += 1`) e limpa `app_settings.structured_output_model_id = None` antes de deletar a linha.

---

### 2.3 `app_settings` (`AppSettings`)

| Coluna | Tipo | Null? | Default | Mudança na `0030` |
|---|---|---|---|---|
| `id` | `SmallInteger` | Não | `1` | Existente (`singleton`) |
| `instance_name` | `String(60)` | Sim | `None` | Existente |
| `new_project_auto_advance` | `JSONType` | Não | `'{}'` | Existente |
| `structured_output_model_id` | `UUID` | **Sim** | `None` | **NOVA** (`FK model_catalog.id ON DELETE SET NULL`) |
| `created_at` / `updated_at` | `DateTime(tz)` | Não | `now()` | Existentes |

**Regras de Validação e Ciclo de Vida (`FR-012`, `Clarifications Q2`)**:
- Quando `structured_output_model_id` for enviado não nulo em `PUT /settings`: o modelo deve existir em `model_catalog` e possuir `provider_profile_id != None` (`422` caso contrário).
- Em `POST /settings/reset`: além de `instance_name = None` e `new_project_auto_advance = {}`, define `structured_output_model_id = None`.

---

### 2.4 `discover_turns` (`DiscoverTurn`)

| Coluna | Tipo | Null? | Default | Mudança na `0030` |
|---|---|---|---|---|
| `envelope_normalized` | `Boolean` | **Não** | `False` | **NOVA** (`server_default=false()`; `True` quando o envelope do turno foi recuperado via `structured_output`) |

**Regra de Auditoria (`FR-014`, `US-02.1`, `US-04.2`)**:
- Permanece `False` quando `parse_envelope` tem sucesso direto, quando o turno `chat` é Markdown puro ou quando o turno falha. Passa para `True` exclusivamente quando `normalize_discover_envelope` recupera um envelope estruturado válido (`PrdEnvelope`, `DecisionsEnvelope` ou `ChatStructuredEnvelope`).

---

### 2.5 `usage_records` (`UsageRecord`) — Sem nova coluna SQL

A tabela `usage_records` já armazena `source` como `VARCHAR` (`str_enum(UsageSource)`) e já permite `agent_run_id IS NULL AND discover_turn_id IS NULL` pela constraint `run_xor_turn`.

Convenção dos registros gerados por `structured_output` (`FR-014`):
- `source = UsageSource.BACKEND` (`"backend"`)
- `project_id = <uuid do projeto>` (obrigatório)
- `epic_id = <uuid do épico | None>`
- `agent_run_id = None`, `discover_turn_id = None`, `agent_id = None`, `agent_version = None`
- `agent_name = "Normalização estruturada"`
- `stage_kind = "structured_fallback"`, `stage_key = "structured_fallback"`, `stage_label = "Normalização estruturada"`
- `run_status = "success"` (quando o modelo respondeu estruturadamente, mesmo que `outcome="unrecoverable"`) ou `"failed"` (quando esgotou retries/erro de validação do Instructor)
- `state = UsageState.COMPLETE` (quando custo calculado pelo catálogo ou reportado pelo LiteLLM estiver presente) ou `UsageState.PARTIAL` (quando apenas tokens estiverem disponíveis, `cost_usd = None`, respeitando `cost_only_when_complete`).

---

## 3. Rastreabilidade de Avisos e Transições de Estado

### Códigos padronizados de `RunWarning` (`AgentRun.warnings`)
- `handoff_retried`: o `runner` detectou falha inicial de `<handoff>` e recuperou o bloco via `--resume` somente leitura (`FR-003`).
- `handoff_unparsed`: o `runner` concluiu a execução sem `<handoff>` válido (após retry ou sem sessão) e encaminhou para avaliação do `backend` (`FR-004`).
- `handoff_normalized`: o `backend` recuperou `HandoffContent` a partir de `last_run.output` via `structured_output` (`FR-006`, `FR-014`).
- `envelope_normalized`: em job de épico (`generate_cards`), o `backend` recuperou `CardsEnvelope` via `structured_output` (`FR-006`, `FR-014`).

### Rastreabilidade em `DiscoverTurn`
- Em turnos de Discover (`close`, `tech_close`, `chat`), quando o envelope é recuperado via `structured_output`, grava-se `turn.envelope_normalized = True` no próprio `DiscoverTurn` além do `UsageRecord` (`UsageSource.BACKEND`, `stage_key="structured_fallback"`) no mesmo `project_id`/`epic_id`, mantendo o contrato de mensagens de `DiscoverMessage` intacto.

### Transições de Estado do Card em Coluna Produtora de Handoff
1. `AgentRun` termina no `runner` com `<handoff>` válido na 1ª tentativa → `produced_handoff` preenchido → `CardHandoff` criado → card avança (`auto_advance`) ou fica `READY_FOR_REVIEW`.
2. `AgentRun` falha `<handoff>` na 1ª tentativa → retry `--resume` read-only no `runner` tem sucesso → `warning: handoff_retried`, `usage` somado, `produced_handoff` preenchido → `CardHandoff` criado → card avança / `READY_FOR_REVIEW`.
3. `AgentRun` permanece sem `<handoff>` após `--resume` (ou sem sessão) → `runner` envia `AGENT_RUN_FINISHED(status="success", handoff=None, warnings=[handoff_unparsed])` e `JOB_FINISHED(status="success", commit_hash=...)` → `backend` salva `card.commit_hash` e `card.pr_url`:
   - **3a (Normalização com sucesso)**: `backend` extrai `HandoffContent` → preenche `last_run.produced_handoff`, adiciona `warning: handoff_normalized`, grava `UsageRecord(BACKEND)`, cria `CardHandoff` → card avança / `READY_FOR_REVIEW`.
   - **3b (Irrecuperável ou sem perfil disponível)**: `backend` marca `last_run.status = FAILED` (`last_run.error = "Invalid handoff: ..."`) e `card.status = FAILED` (`card.last_error = last_run.error`, mantendo `card.commit_hash`) → broadcast de `last_run` e `card`, **sem** avançar de coluna (`FR-015`, `SC-003`).
