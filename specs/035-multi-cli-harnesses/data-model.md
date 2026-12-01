# Data Model: Suporte Extensível a Múltiplos Harnesses CLI

**Feature**: `035-multi-cli-harnesses` | **Date**: 2026-12-01

---

## 1. Registro Declarativo em Código: `HarnessSpec` (não persistido em tabela)

Definido em `backend/app/core/harnesses.py` (sem CRUD de usuário):

| Campo | Tipo | Descrição |
|---|---|---|
| `id` | `ModelHarness` (`StrEnum`) | Identificador imutável (`"claude"`, `"agy"`, `"litellm"`). |
| `label` | `str` | Rótulo exibido na interface (ex.: `"CLI Claude + Plataforma"`, `"CLI Antigravity (agy)"`, `"Exclusivo da Plataforma (API)"`). |
| `description` | `str` | Texto explicativo exibido no formulário de cadastro de modelo. |
| `kind` | `Literal["cli", "api"]` | `"cli"` executa via adaptador no Runner e pode ser atribuído a `Agent`; `"api"` executa somente na plataforma. |
| `profile_policy` | `Literal["none", "optional", "required"]` | Regra de vínculo com `ProviderProfile`. |
| `allowed_providers` | `frozenset[ProviderKind] \| None` | `None` = qualquer provedor; conjunto vazio = nenhum (`profile_policy == "none"`); subconjunto = provedores aceitos. |
| `env_mapping` | `Mapping[str, str]` | Mapeamento declarativo das chaves de `ProviderProfile` (`"base_url"`, `"token"`) para variáveis de ambiente do processo no Runner. |
| `supports_structured_output` | `bool` | Se modelos desse harness (quando tiverem `ProviderProfile`) podem participar da normalização estruturada da plataforma e do seletor de `AppSettings`. |

### Entradas iniciais registradas

| `id` | `kind` | `profile_policy` | `allowed_providers` | `env_mapping` | `supports_structured_output` |
|---|---|---|---|---|---|
| `claude` | `cli` | `optional` | `{anthropic}` | `base_url → ANTHROPIC_BASE_URL`, `token → ANTHROPIC_AUTH_TOKEN` | `True` (quando tem perfil) |
| `agy` | `cli` | `none` | `∅` | `{}` | `False` |
| `litellm` | `api` | `required` | `None` (todos os 7 `ProviderKind`) | `{}` | `True` |

---

## 2. Alteração de Schema: `model_catalog` (`ModelCatalogEntry`)

**Migração Alembic**: `backend/alembic/versions/0031_multi_cli_harnesses.py` (revisão pai: `0030_structured_output_recovery`).

### Alterações na tabela `model_catalog`

- **Constraint removida**: unicidade global sobre `identifier` (`uq_model_catalog_identifier` / unique constraint gerada na coluna `identifier`).
- **Constraint adicionada**: `UniqueConstraint("harness", "identifier", name="uq_model_catalog_harness_identifier")`.
- **Colunas inalteradas**:
  - `id` (`UUID`, PK)
  - `title` (`String(200)`, `UNIQUE`)
  - `identifier` (`String(200)`, não-nulo, agora único em conjunto com `harness`)
  - `harness` (`String(40)`, default `"claude"`, imutável após criação)
  - `instructor_mode` (`String(20)`, default `"auto"`)
  - `provider_profile_id` (`UUID | None`, FK `provider_profiles.id` `ON DELETE RESTRICT`)
  - `input_price_per_mtok`, `output_price_per_mtok` (`Numeric(14, 6) | None`)
- **Compatibilidade SQLite / PostgreSQL**: migração executada via `op.batch_alter_table("model_catalog")` para suportar ambos os motores (PostgreSQL em produção e SQLite em testes), inspecionando/removendo a constraint única anterior de `identifier` com segurança e criando `uq_model_catalog_harness_identifier`.

### Regras de validação do Catálogo (derivadas de `HarnessSpec`)

1. `harness` deve existir em `HARNESS_REGISTRY`; não pode ser alterado em `PATCH /api/v1/models/{id}`.
2. `profile_policy == "none"` (`agy`): `provider_profile_id` **deve** ser `None`; enviar qualquer `provider_profile_id` retorna HTTP 422.
3. `profile_policy == "required"` (`litellm`): `provider_profile_id` é obrigatório; `None` retorna HTTP 422.
4. `profile_policy == "optional"` (`claude`): `provider_profile_id` pode ser `None` (login local) ou apontar para um `ProviderProfile` cujo `provider` esteja em `allowed_providers`.
5. `AppSettings.structured_output_model_id`: aceita apenas modelos cuja `HarnessSpec.supports_structured_output` seja `True` e `provider_profile_id is not None`.
6. `ProviderProfile` update: trocar `provider` de um perfil é bloqueado (HTTP 409) se existir qualquer `ModelCatalogEntry` vinculado cujo `HarnessSpec.allowed_providers` não contenha o novo `provider` (generalizando a regra atual de `ProviderProfileClaudeModelsError` para qualquer harness com restrição de provedor).

---

## 3. Alterações em `Agent`, `Agent.snapshot()` e `StepSpec`

Nenhuma migração de tabela é necessária em `agents`, `agent_runs` ou `discover_turns`:

- **Validação em `AgentCreate` / `AgentUpdate`** (`backend/app/services/agents.py`):
  - `_find_model()` aceita qualquer `ModelCatalogEntry` cuja `HarnessSpec.kind == "cli"` (antes exigia `entry.harness == ModelHarness.CLAUDE`).
  - `model_id = None` continua válido e resolve para `harness = "claude"`.
- **`Agent.snapshot()`** (`backend/app/models/agent.py`):
  - Passa a incluir `"harness": self.model.harness if self.model is not None else ModelHarness.CLAUDE.value`.
  - Snapshots antigos gravados em `agent_runs.agent_snapshot` e `discover_turns.agent_snapshot` sem a chave `"harness"` são interpretados como `"claude"`.
- **`StepSpec`** (`backend/app/schemas/agents.py`):
  - Novo campo `harness: str = ModelHarness.CLAUDE.value`.
  - Mantém `agent_env` resolvido somente no momento do despacho (nunca salvo no snapshot).
- **Discover session invalidation** (`backend/app/services/discover.py`):
  - `resumed_session_id()` compara:
    - `previous.get("harness") or "claude"` vs `snapshot.get("harness") or "claude"`
    - `previous.get("model")` vs `snapshot.get("model")`
    - `previous.get("provider_profile_id")` vs `snapshot.get("provider_profile_id")`
  - Qualquer divergência retorna `None`, forçando nova sessão com transcrição completa.

---

## 4. `Runner`, `RunnerConnection` e Persistência de Harnesses

Nenhuma nova coluna obrigatória na tabela `runners`:

- **`Runner.system_info`** (JSON já existente em `runners`):
  - `_system_info()` em `backend/app/services/runners.py` passa a armazenar `"harnesses": sorted(set(harnesses))` ao lado de `"repos"` e `"projects"`.
  - Função auxiliar `stored_harnesses(runner: Runner) -> list[str]` lê `runner.system_info.get("harnesses")`, retornando `["claude"]` para linhas legadas (ou runners v9).
- **`RunnerConnection`** (estado em memória em `backend/app/services/connection_manager.py`):
  - Novo campo `harnesses: frozenset[str] = frozenset({ModelHarness.CLAUDE.value})`.
  - Novo campo `protocol_version: int = 9` (informativo/diagnóstico).
  - Método `supports(required: Iterable[str]) -> bool`: retorna `frozenset(required) <= self.harnesses`.
- **`RunnerRead`** (`backend/app/schemas/runner.py`):
  - Novo campo `harnesses: list[str] = Field(default_factory=list)` (ordenado; lê de `conn.harnesses` enquanto online, ou `stored_harnesses(runner)` quando offline).

---

## 5. Matriz de Transições no Roteamento de Despacho

Para qualquer despacho (Card, Épico `generate_cards` ou Discover) com `owner_id`, `project_id` e `required = required_harnesses(steps)`:

| Condição das máquinas do `owner_id` | Card (`JOB_DISPATCH`) | Épico (`generate_cards`) | Discover (`DISCOVER_DISPATCH`) |
|---|---|---|---|
| Nenhuma máquina online não-draining | `QUEUED` (inalterado) | Aguarda na fila (inalterado) | Falha com `NO_RUNNER` (inalterado) |
| Há máquina online, mas **nenhuma** satisfaz `required <= conn.harnesses` | **Falha imediata** (`CardStatus.FAILED` com `last_error` listando harnesses ausentes) | **Falha imediata** (`epic_execution.fail_queued_job` com erro listando harnesses ausentes) | **Falha imediata** (`_fail_discover_job` com erro listando harnesses ausentes) |
| Há máquina compatível (`required <= conn.harnesses`), mas **nenhuma compatível** tem o clone de `project_id` | `WAITING_CLONE` oferecendo **apenas** máquinas compatíveis no `CloneRequest` | `waiting_clone_at` oferecendo **apenas** máquinas compatíveis no `CloneRequest` | `DiscoverTurnStatus.WAITING_CLONE` oferecendo **apenas** máquinas compatíveis |
| Há máquina compatível **com** o clone, mas todas com slots ocupados | `WAITING_SLOT` (inalterado) | Aguarda vaga (inalterado) | Sem limite de slot — despacha na menos ocupada |
| Há máquina compatível **com** o clone e vaga disponível | Despacha `JOB_DISPATCH` na menos ocupada | Despacha `EPIC_DISPATCH` na menos ocupada | Despacha `DISCOVER_DISPATCH` na menos ocupada |

### Regra de resolução de preços e credenciais com `(harness, identifier)`

- **`provider_profiles.agent_envs(session, specs)`**:
  - Agrupa specs por `(spec.harness, spec.model)` apenas para harnesses com `HARNESS_REGISTRY[harness].env_mapping` não vazio.
  - Consulta `ModelCatalogEntry` filtrando por `(ModelCatalogEntry.harness, ModelCatalogEntry.identifier)` em vez de apenas `identifier`.
  - Mapeia `base_url` e `token` para os nomes de env vars declarados em `env_mapping`.
- **`usage._catalog_prices(...)`**:
  - Extrai o `harness` do `agent_snapshot` da execução (default `"claude"`).
  - Busca entradas em `ModelCatalogEntry` por `(harness, identifier)` (para o modelo do agente e submodelos do mesmo harness), com fallback para lookup único por `identifier` apenas quando não houver ambiguidade entre harnesses.
- **`structured_output.resolve_structured_model(...)`**:
  - Filtra fallback do modelo do agente verificando `HARNESS_REGISTRY[entry.harness].supports_structured_output is True` e qualificando por `(agent_harness, agent_model_identifier)` quando `agent_model_id` não for fornecido.
