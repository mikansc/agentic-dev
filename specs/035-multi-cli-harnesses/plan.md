# Implementation Plan: Suporte Extensível a Múltiplos Harnesses CLI

**Branch**: `035-multi-cli-harnesses` | **Date**: 2026-12-01 | **Spec**: [spec.md](./spec.md)

**Input**: Feature specification from `/specs/035-multi-cli-harnesses/spec.md`

---

## Summary

Destravar a plataforma — hoje restrita a `claude` (CLI) e `litellm` (API interna) — para suportar múltiplos harnesses CLI pré-cadastrados em código, entregando `claude` e `agy` (Antigravity CLI) já nesta versão com o mínimo de configuração para o usuário:

1. **Backend (Registro Declarativo & Catálogo)**: centralizar os metadados e políticas de cada harness em `backend/app/core/harnesses.py` (`HARNESS_REGISTRY`), expor `GET /api/v1/harnesses` para o Frontend, migrar `model_catalog` para unicidade composta `(harness, identifier)` (`0031_multi_cli_harnesses.py`), aceitar qualquer harness `kind == "cli"` em `Agent`, qualificar lookups de credenciais/preços/structured-output por `(harness, identifier)` e incluir `harness` em `Agent.snapshot()` / `StepSpec` (invalidando sessões do Discover ao trocar de harness).
2. **Protocolo v10 (Retrocompatível com v9) & Roteamento**: aceitar runners v9 (assumindo `harnesses = {"claude"}`) e v10+ (reportando `harnesses` detectados via `shutil.which` em `RUNNER_REGISTER` e `RUNNER_RESCAN → RUNNER_REPOS`). Filtrar máquinas no `ConnectionManager` por `required_harnesses(steps) <= conn.harnesses` (ignorando passos com `Agent.command`), falhando imediatamente quando nenhuma máquina online possui os harnesses exigidos e filtrando `CloneRequest` apenas para máquinas compatíveis.
3. **Runner (Adaptadores Modulares)**: criar `runner/agentic_runner/harnesses/` (`base.py`, `registry.py`, `claude.py`, `agy.py`) para encapsular construção de comando, env/redação, tradução best-effort de `CommandPolicy`/MCP (`--settings`, `--sandbox`, `--mode accept-edits` no `agy`, com `WorkspaceGuard` obrigatório em `can_write=False`), parser de saída normalizado para `RunUsage` (`AgyOutputParser` + extensão de `step_summary.py`) e detecção robusta de `SessionNotFound` (inclusive exit 0 com novo `conversation_id` no `agy`).
4. **Frontend (Dinâmico & Discreto)**: consumir `GET /api/v1/harnesses` em `ModelFormDialog` e `ModelCatalog`, listar todos os modelos CLI com indicação do harness em `AgentForm` e `AgentCatalog`, ocultar modelos não-elegíveis nas Configurações Globais e exibir badges dos harnesses detectados por máquina em `RunnerPage`.

---

## Technical Context

**Language/Version**: Python 3.12+ (Backend & Local Runner), TypeScript 5.x + React 19 (Frontend)

**Primary Dependencies**:
- Backend: FastAPI, SQLAlchemy 2.0 (async), Alembic, Pydantic v2, LiteLLM + Instructor
- Runner: Typer, websockets, rich, asyncio subprocess, stdlib (`shutil`, `shlex`, `json`)
- Frontend: React 19, TypeScript (strict), Styled Components, TanStack Query, Axios, lucide-react

**Storage**: PostgreSQL (produção) e SQLite async (testes), via Alembic (`0031_multi_cli_harnesses.py`); metadados de harnesses em código (sem nova tabela) e `Runner.system_info` JSON para persistir últimos harnesses reportados por máquina.

**Testing**: `pytest` + `pytest-asyncio` (Backend e Runner), `vitest` + Testing Library (Frontend), `tsc --noEmit` / `mypy` / `pyright`.

**Target Platform**: Control plane web em container Linux + Local Runner CLI em macOS/Linux (Python).

**Project Type**: Multi-component web application (`backend/` + `frontend/` + `runner/` + `mcp-server/`).

**Performance Goals**:
- Detecção de harnesses no Runner via `shutil.which` em `< 50 ms` no registro/rescan (zero polling contínuo).
- Falha rápida de despacho por harness ausente em `< 2 s` (síncrono na decisão de despacho).
- Streaming em tempo real linha a linha no `AgyOutputParser` sem buffering extra.

**Constraints**:
- Compatibilidade estrita com Runners v9 conectados durante atualização gradual (zero desconexão forçada).
- Zero Tailwind CSS no Frontend (apenas Styled Components).
- Zero perguntas novas obrigatórias em `agentic-runner setup`.
- Proteção obrigatória via `WorkspaceGuard` em toda execução `can_write = False` independentemente do harness.

**Scale/Scope**: Registro em código com 3 harnesses iniciais (`claude`, `agy`, `litellm`) projetado para extensão O(1) a novos CLIs; alterações cirúrgicas em ~18 módulos do backend, ~8 módulos do runner e ~10 módulos do frontend + testes unitários/integração e ADR-0022.

---

## Constitution Check

*GATE: Evaluated before Phase 0 and re-evaluated after Phase 1 design.*

| Princípio da Constituição | Gate Pré-Pesquisa | Gate Pós-Design (Phase 1) | Evidência / Justificativa |
|---|---|---|---|
| **I. Cloud Control Plane & Local Runner Security (NON-NEGOTIABLE)** | PASS | PASS | Toda execução de CLI (`claude`, `agy`) permanece exclusiva no Local Runner sobre conexão WebSocket reversa (WSS). `agy` não envia nem recebe credenciais pelo WebSocket; `claude` mantém redação de segredos. `WorkspaceGuard` permanece obrigatório em modo read-only. |
| **II. Event-Driven Reactive Kanban** | PASS | PASS | Colunas, cadeias de agentes, `auto_advance` e handoffs preservados integralmente; cadeias mistas de harnesses na mesma coluna são roteadas atomicamente para máquinas compatíveis. |
| **III. Epic Lifecycle & Spec-Driven Workflow** | PASS | PASS | Discover, Refinamento Técnico e Geração de Cards funcionam com qualquer harness CLI (`claude` e `agy`), invalidando sessões ao trocar de harness e preservando o fluxo de épicos. |
| **IV. Strict Technology Stack Constraints** | PASS | PASS | Backend Python 3.12+ / FastAPI / SQLAlchemy 2.0 async / Alembic / Pydantic v2; Runner Python / Typer / websockets; Frontend React 19 / TypeScript strict / Styled Components (sem Tailwind). |
| **V. Test-First & Real-Time Observability** | PASS | PASS | Streaming em tempo real preservado para `agy` (`text_delta` e `⚙ <tool>`); plano inclui suítes `pytest` (backend + runner) e `vitest` (frontend) cobrindo contratos REST, WebSocket v9/v10 e adaptadores. |
| **Governance — ADR obrigatório para protocolo do Runner e schema de BD** | PASS (planejado) | PASS | [adr-0022-multi-cli-harnesses.md](./adr-0022-multi-cli-harnesses.md) criado documentando protocolo v10 (retrocompatível v9) e migração `0031_multi_cli_harnesses`. |

**Resultado dos Gates**: **APROVADO** — nenhuma violação não justificada.

---

## Project Structure

### Documentation (this feature)

```text
specs/035-multi-cli-harnesses/
├── spec.md                              # Especificação funcional (US1–US4, FR-001–FR-016)
├── plan.md                              # Este arquivo (/speckit-plan)
├── research.md                          # Phase 0: fatos empíricos (agy 1.5.18) e decisões R1–R8
├── data-model.md                        # Phase 1: HarnessSpec, migração 0031, snapshot e roteamento
├── quickstart.md                        # Phase 1: cenários executáveis de validação ponta a ponta
├── adr-0022-multi-cli-harnesses.md      # Governance: ADR de protocolo v10 e schema model_catalog
├── checklists/
│   └── requirements.md                  # Checklist de qualidade da spec (16/16)
└── contracts/
    ├── rest-api.md                      # GET /api/v1/harnesses e evoluções REST
    ├── runner-protocol.md               # Protocolo v10/v9 e contratos HarnessAdapter / OutputParser
    └── ui.md                            # Regras de UI para Modelos, Agentes, Configurações e /runner
```

### Source Code (repository root)

```text
backend/
├── alembic/versions/
│   └── 0031_multi_cli_harnesses.py      # [NEW] Troca UNIQUE(identifier) → UNIQUE(harness, identifier)
├── app/
│   ├── core/
│   │   └── harnesses.py                 # [NEW] HARNESS_REGISTRY declarativo (claude, agy, litellm) e helpers
│   ├── models/
│   │   ├── enums.py                     # [MOD] ModelHarness.AGY = "agy"
│   │   ├── model_catalog.py             # [MOD] UniqueConstraint("harness", "identifier")
│   │   └── agent.py                     # [MOD] Agent.snapshot() inclui "harness"
│   ├── schemas/
│   │   ├── harnesses.py                 # [NEW] HarnessRead schema para GET /api/v1/harnesses
│   │   ├── model_catalog.py             # [MOD] ModelRef inclui harness; validação baseada em HARNESS_REGISTRY
│   │   ├── agents.py                    # [MOD] StepSpec.harness: str = "claude"
│   │   ├── runner.py                    # [MOD] RunnerRead.harnesses: list[str]
│   │   └── ws_messages.py               # [MOD] MIN_RUNNER_PROTOCOL_VERSION=9, RUNNER_PROTOCOL_VERSION=10, harnesses em RunnerRegister/RunnerRepos
│   ├── api/
│   │   ├── websocket.py                 # [MOD] Aceita v9 (default ["claude"]) e v10+ (msg.harnesses); atualiza harnesses no RUNNER_REPOS
│   │   └── v1/
│   │       ├── harnesses.py             # [NEW] Router GET /api/v1/harnesses
│   │       └── __init__.py / main.py    # [MOD] Registra router de harnesses
│   └── services/
│       ├── model_catalog.py             # [MOD] Unicidade (harness, identifier) e validação via HARNESS_REGISTRY
│       ├── provider_profiles.py         # [MOD] agent_envs por (harness, identifier) + env_mapping; generaliza guarda de troca de provider
│       ├── agents.py                    # [MOD] _find_model aceita qualquer harness kind == "cli"
│       ├── app_settings.py              # [MOD] Valida supports_structured_output no modelo global
│       ├── structured_output.py         # [MOD] Desambigua lookup por harness + valida supports_structured_output
│       ├── usage.py                     # [MOD] _catalog_prices desambiguado por (harness, identifier)
│       ├── runners.py                   # [MOD] Persiste/lê harnesses em Runner.system_info e RunnerRead
│       ├── connection_manager.py        # [MOD] RunnerConnection.harnesses, supports(), filtro de candidates/needs_clone/pick_runner por harnesses
│       ├── clones.py                    # [MOD] open_for_dispatch e confirmation filtram máquinas por required_harnesses
│       ├── discover.py                  # [MOD] resumed_session_id compara ("harness", "model", "provider_profile_id")
│       └── orchestrator.py              # [MOD] required_harnesses(steps), falha rápida quando falta harness, roteamento card/epic/discover
└── tests/
    ├── test_harnesses.py                # [NEW] Registry, GET /harnesses, unicidade (harness, identifier), validações
    ├── test_runner_harness_routing.py   # [NEW] v9 vs v10, rescan, cadeias mistas, fail-fast, clone×harness, Agent.command
    └── (updates em testes existentes de model_catalog, agents, discover, provider_profiles, usage)

runner/
├── agentic_runner/
│   ├── harnesses/                       # [NEW] Pacote modular de adaptadores CLI
│   │   ├── __init__.py
│   │   ├── base.py                      # OutputParser & HarnessAdapter protocols + helpers compartilhados
│   │   ├── registry.py                  # HARNESS_ADAPTERS, get_adapter(), detect_available_harnesses()
│   │   ├── claude.py                    # ClaudeAdapter (encapsula lógica atual + --agent-command)
│   │   └── agy.py                       # AgyAdapter + AgyOutputParser (stream-json, --settings, session mismatch)
│   ├── tools/
│   │   ├── agent_output.py              # [MOD] Mantém AgentOutputParser (Claude) e merge_usage reutilizável pelos adaptadores
│   │   └── step_summary.py              # [MOD] Estende mapeamento de ferramentas para tools do agy
│   ├── client.py                        # [MOD] PROTOCOL_VERSION=10; envia harnesses em RUNNER_REGISTER e RUNNER_RESCAN → RUNNER_REPOS
│   └── executor.py                      # [MOD] Delega execução, env/redação, parser e session_not_found para get_adapter(step["harness"])
└── tests/
    ├── test_agy_adapter.py              # [NEW] Build de comando, permissões --settings, AgyOutputParser, usage, session_not_found exit 0
    ├── test_harness_registry.py         # [NEW] Detecção via PATH, fallback Agent.command, isolamento --agent-command ao claude
    └── (updates em test_executor_handoff.py, test_client.py, test_runner_registration.py)

frontend/
├── src/
│   ├── types/api.ts                     # [MOD] HarnessInfo, ModelHarness inclui 'agy', ModelRef.harness, RunnerMachine.harnesses
│   ├── services/api.ts                  # [MOD] api.listHarnesses() -> GET /api/v1/harnesses
│   ├── hooks/useModels.ts               # [MOD] useHarnesses() hook (TanStack Query)
│   ├── components/
│   │   ├── settings/
│   │   │   ├── modelRules.ts            # [MOD] Regras dinâmicas dirigidas por HarnessInfo (remove listas fixas)
│   │   │   ├── ModelFormDialog.tsx      # [MOD] Select dinâmico de harness, ocultação/adaptação de perfil e instructor_mode
│   │   │   ├── ModelCatalog.tsx         # [MOD] Rótulo dinâmico de harness e guarda do botão "Testar extração"
│   │   │   └── GlobalSettingsForm.tsx   # [MOD] Filtra apenas modelos com supports_structured_output && provider_profile_id
│   │   └── agents/
│   │       ├── AgentForm.tsx            # [MOD] Filtra modelos kind === 'cli', exibe "Título · harness"
│   │       └── AgentCatalog.tsx         # [MOD] Exibe indicação discreta do harness do modelo no agente
│   └── pages/
│       └── RunnerPage.tsx               # [MOD] Exibe badges dos harnesses CLI detectados em cada máquina
└── (testes vitest atualizados/novos para ModelFormDialog, modelRules, AgentForm, RunnerPage)
```

**Structure Decision**: Manter a estrutura multi-pacote existente (`backend/`, `runner/`, `frontend/`), adicionando apenas dois módulos coesos — `backend/app/core/harnesses.py` (metadados/políticas declarativas) e `runner/agentic_runner/harnesses/` (adaptadores de execução CLI) — preservando separação limpa entre Control Plane e Local Runner sem introduzir novos pacotes ou serviços.

---

## Complexity Tracking

Nenhuma violação da Constituição. A única adição estrutural é a camada de adaptadores no Runner (`runner/agentic_runner/harnesses/`), que é estritamente necessária porque CLIs distintos (`claude` vs `agy`) diferem em sintaxe de argumentos (`-p <prompt>` vs `-p -- <prompt>`), modelo de permissões (`--settings` vs `--allowedTools`), schema NDJSON (`event` vs `type`) e semântica de sessão expirada (exit 0 com novo `conversation_id` vs exit ≠ 0), tornando inviável um simples template de string.
