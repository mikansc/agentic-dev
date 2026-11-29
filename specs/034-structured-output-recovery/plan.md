# Implementation Plan: Recuperação e Normalização de Saídas Estruturadas Multi-Provedor

**Branch**: `034-structured-output-recovery` | **Date**: 2026-11-28 | **Spec**: [spec.md](spec.md)

**Input**: Feature specification from `specs/034-structured-output-recovery/spec.md`

## Summary

Reduzir falhas de formatação estrutural entre múltiplos modelos e provedores nos cinco fluxos estruturados da plataforma (`HandoffContent`, `PrdEnvelope`, `DecisionsEnvelope`, `CardsEnvelope` e blocos estruturados em `DiscoverTurnKind.CHAT`) por meio de uma arquitetura coordenada em duas camadas:

1. **Camada 1 — Retomada local somente leitura no `runner` (`Frente B`)**: quando o último agente de uma coluna produtora de handoff falhar na validação stdlib de `<handoff>{json}</handoff>` e possuir sessão retomável (`session_id`, sem `command` próprio), o `runner` executa no máximo **1 retry via `--resume`** sob `WorkspaceGuard` e flags somente leitura, preservando o texto original, somando o consumo (`merge_usage`) e emitindo `handoff_retried`. Se ainda falhar (ou não houver sessão), o `runner` conclui preservando `commit_hash`/`pr_url` e envia a resposta bruta (`handoff=None`, warning `handoff_unparsed`) ao `backend` dentro do protocolo `v9` vigente.
2. **Camada 2 — Normalização estruturada no `backend` (`Frente A`, `instructor` + `litellm`)**: serviço reutilizável `structured_output` baseado em `instructor.from_litellm(acompletion)` com contrato anti-alucinação (`ExtractedResult[T] | UnrecoverableOutput`), `temperature=0`, `max_retries=2` e timeout de `30s`. Reaproveita `ProviderProfile` (estendido com 7 opções fechadas de `ProviderKind` e `base_url` opcional nas 5 nuvens padrão), `ModelCatalogEntry` (estendido com `instructor_mode` e `harness = "litellm"` exclusivo da plataforma) e `AppSettings` (`structured_output_model_id` opcional com fallback automático para o modelo/perfil do agente), além de oferecer diagnóstico interativo ("Testar extração estruturada") nas abas Modelos e Geral e rastreabilidade dedicada em `UsageRecord` (`UsageSource.BACKEND`, estágio `structured_fallback`).

Detalhes das decisões em [research.md](research.md) e [adr-0021-structured-output-recovery.md](adr-0021-structured-output-recovery.md).

## Technical Context

**Language/Version**: Python 3.12 (`backend`, `runner`, `mcp-server`); TypeScript strict + React 19 (`frontend`)

**Primary Dependencies**:
- `backend`: FastAPI, SQLAlchemy 2.0 async, Alembic, Pydantic v2, `cryptography` (Fernet), **novas**: `instructor` e `litellm` (`acompletion` assíncrono, telemetria desativada);
- `runner`: Typer, `websockets`, `rich` e stdlib (`json`, `re`) — **sem dependências novas** (sem Pydantic nem SDKs de LLM);
- `frontend`: React 19, TanStack Query, **Styled Components** (sem Tailwind CSS), `lucide-react`;
- `mcp-server`: MCP Python SDK, `httpx`, Pydantic v2.

**Storage**: PostgreSQL (produção) e SQLite/`aiosqlite` (testes). Nova migração Alembic `0030_structured_output_recovery` (`down_revision = "0029"`) alterando `provider_profiles`, `model_catalog` e `app_settings` ([data-model.md](data-model.md)).

**Testing**: `pytest` + `pytest-asyncio` + `pytest-xdist` (`backend`, `runner`, `mcp-server`), `mypy --strict`; `Vitest` + Testing Library + `tsc --noEmit` (`frontend`).

**Target Platform**: Cloud Control Plane (Linux/Render) + Local Runner Daemon (macOS/Linux via WebSocket reverso `v9`).

**Project Type**: Aplicação web distribuída (`backend` + `frontend`) com daemon local (`runner`) e servidor MCP (`mcp-server`).

**Performance Goals**:
- Zero chamadas adicionais e zero latência extra em turnos de `chat` respondidos em Markdown puro (`SC-004`).
- Timeout máximo de `30s` por normalização de fallback no `backend` e `15s` no endpoint de diagnóstico em `/settings`, permitindo configurar e testar um modelo em menos de `30s` (`SC-005`).

**Constraints**:
- Protocolo WebSocket permanece na versão `v9` (sem corte seco `4426`, `FR-016`).
- Retomada `--resume` no `runner` é limitada a 1 tentativa estritamente somente leitura sob `WorkspaceGuard` (`FR-001`, `FR-002`).
- Proibição de fabricar dados ausentes via união discriminada `ExtractedResult[T] | UnrecoverableOutput` e atuação restrita a falhas estruturais de formato, nunca após erro de regra de negócio (`FR-006`, `FR-008`, `SC-002`).
- Segredos de `ProviderProfile` nunca expostos em respostas, logs, warnings ou diagnósticos (`FR-017`).

**Scale/Scope**: 4 pacotes (`backend`, `runner`, `frontend`, `mcp-server`), 1 migração (`0030`), 1 novo módulo de serviço central no `backend` (`structured_output.py`), 1 endpoint REST novo (`POST /api/v1/settings/structured-output/test`) e ajustes incrementais nos fluxos de Handoff, Discover, Épicos, Configurações e Consumo.

## Constitution Check

*GATE: Must pass before Phase 0 research. Re-check after Phase 1 design.*

| Princípio | Como o plano atende | Status |
|---|---|---|
| I. Cloud Control Plane & Local Runner Security | O `runner` continua iniciando conexão WSS de saída; código e git seguem exclusivamente locais. O retry `--resume` roda sob `WorkspaceGuard` read-only. O `backend` faz apenas chamadas HTTPS de saída a provedores de LLM com tokens Fernet write-only para normalizar texto, sem acesso a código local. | ✅ |
| II. Event-Driven Reactive Kanban | `auto_advance` só dispara após handoff válido (direto, `--resume` ou normalizado no `backend`). Handoff irrecuperável marca `AgentRun` e `TaskCard` como `failed` bloqueando avanço, mas preserva `commit_hash`/`pr_url`. | ✅ |
| III. Epic Lifecycle & Spec-Driven Workflow | Mantém intactas as 5 etapas do ciclo de vida de Épicos; normaliza apenas falhas estruturais de `PrdEnvelope`, `DecisionsEnvelope` e `CardsEnvelope` sem contornar validações de negócio como `epic_technical.apply_decisions`. | ✅ |
| IV. Strict Technology Stack Constraints | Python 3.12 + FastAPI + SQLAlchemy 2.0 async + Alembic + Pydantic v2 no `backend`; Typer + stdlib no `runner`; React 19 + TypeScript strict + **Styled Components** (zero Tailwind) no `frontend`. | ✅ |
| V. Test-First & Real-Time Observability | Suítes `pytest` e `Vitest`, tipagem estrita (`mypy --strict`, `tsc`), logs em tempo real no `--resume`, `RunWarning`s rastreáveis e `UsageRecord` dedicado (`UsageSource.BACKEND`). | ✅ |
| Governance (ADR) | Mudança de schema (`0030`) e inclusão de `instructor` + `litellm` documentadas formalmente em [adr-0021-structured-output-recovery.md](adr-0021-structured-output-recovery.md). | ✅ |

**Re-check pós-design (Phase 1)**: ✅ Aprovado. Os contratos ([rest-api.md](contracts/rest-api.md), [runner-protocol.md](contracts/runner-protocol.md), [ui.md](contracts/ui.md)) e o [data-model.md](data-model.md) respeitam integralmente a Constituição v2.0.0 sem necessidade de exceções em *Complexity Tracking*.

## Project Structure

### Documentation (this feature)

```text
specs/034-structured-output-recovery/
├── spec.md                                  # Especificação de requisitos e esclarecimentos
├── plan.md                                  # Este plano de implementação
├── research.md                              # Decisões técnicas R1–R12
├── data-model.md                            # Esquema 0030, enums, validações e estados
├── adr-0021-structured-output-recovery.md   # ADR formal (Governance)
├── quickstart.md                            # Guia executável de validação ponta a ponta
├── contracts/
│   ├── rest-api.md                          # Contratos REST (/provider-profiles, /models, /settings, /usage)
│   ├── runner-protocol.md                   # Contrato CLI --resume e WebSocket v9
│   └── ui.md                                # Contrato de componentes React + Styled Components
├── checklists/
│   └── requirements.md                      # Checklist de qualidade da spec (16/16)
└── tasks.md                                 # Lista de tarefas executáveis (T001–T050)
```

### Source Code (repository root)

```text
backend/
├── pyproject.toml                                         # + instructor, litellm
├── alembic/versions/0030_structured_output_recovery.py    # NOVO: provider, base_url nullable, instructor_mode, structured_output_model_id, discover_turns.envelope_normalized
├── app/models/
│   ├── enums.py                                           # + ProviderKind, ModelHarness, InstructorMode, UsageSource.BACKEND
│   ├── provider_profile.py                                # + provider, base_url nullable
│   ├── model_catalog.py                                   # + instructor_mode
│   ├── app_settings.py                                    # + structured_output_model_id
│   └── discover.py                                        # + DiscoverTurn.envelope_normalized
├── app/schemas/
│   ├── provider_profiles.py                               # + provider, validação condicional de base_url
│   ├── model_catalog.py                                   # + harness ("claude"|"litellm"), instructor_mode, used_in_settings
│   └── app_settings.py                                    # + structured_output_model_id, StructuredOutputTestRequest/Result
├── app/services/
│   ├── structured_output.py                               # NOVO: complete_structured[T], ExtractedResult/UnrecoverableOutput, resolução de modelo/modo, probe de teste
│   ├── handoffs.py                                        # + normalize_handoff_output delegando a structured_output.complete_structured
│   ├── provider_profiles.py                               # + trava 409 ao mudar provider de anthropic com modelos claude; agent_envs com base_url opcional
│   ├── model_catalog.py                                   # + regras harness/profile, trava 409 e deleção "em uso" com app_settings
│   ├── agents.py                                          # + recusa 422 para modelos harness != "claude"
│   ├── app_settings.py                                    # + update/reset de structured_output_model_id
│   ├── discover_envelope.py                               # + looks_like_json_attempt(output), normalize_discover_envelope e normalize_cards_envelope
│   ├── discover.py                                        # + fallback assíncrono em close, tech_close e chat seletivo (+ turn.envelope_normalized)
│   ├── epic_execution.py                                  # + fallback assíncrono em generate_cards (CardsEnvelope)
│   ├── orchestrator.py                                    # + fallback de Handoff em _finish_card_job e falha limpa preservando commit_hash
│   └── usage.py                                           # + record_backend_usage_safely (UsageSource.BACKEND, stage structured_fallback)
├── app/api/v1/
│   ├── settings.py                                        # + POST /settings/structured-output/test
│   └── models.py                                          # + propagação de used_in_settings em ModelInUseError
└── tests/
    ├── test_migration_0030.py                             # NOVO: upgrade/downgrade e defaults em dados existentes
    ├── test_structured_output.py                          # NOVO: modos, anti-alucinação, resolução de modelo, redaction, probe
    ├── test_provider_profiles_api.py                      # + 7 provedores, base_url opcional/obrigatória, bloqueio 409
    ├── test_models_api.py                                 # + harness litellm, instructor_mode, imutabilidade, deleção em uso com settings
    ├── test_app_settings.py                               # + structured_output_model_id, reset e endpoint /test
    ├── test_discover_orchestration.py                     # + fallback close/tech_close/chat seletivo e fronteira com apply_decisions
    ├── test_handoff_dispatch.py                           # + fallback no backend e preservação de commit_hash na falha
    └── test_usage_recording.py                            # + UsageSource.BACKEND no resumo, épico e listagem de chamadas

runner/
├── agentic_runner/
│   └── executor.py                                        # + {session_flags} em DEFAULT_AGENT_COMMAND, retry --resume read-only em handoff, handoff_unparsed sem abortar commit_hash
└── tests/
    └── test_executor_handoff.py                           # + retry --resume read-only, preservação de output, merge_usage, skip sem sessão, commit_hash preservado

frontend/src/
├── types/api.ts                                           # + ProviderKind, ModelHarness, InstructorMode, UsageSource='backend', tipos de settings/test
├── services/api.ts                                        # + testStructuredOutput(modelId) e novos campos
├── components/settings/
│   ├── providerRules.ts (+ .test.ts)                      # + regras dos 7 provedores e URL opcional vs. obrigatória
│   ├── ProviderProfileFormDialog.tsx (+ .test.tsx)        # + seletor Provedor e URL dinâmica
│   ├── ProviderProfileList.tsx (+ .test.tsx)              # + coluna Provedor e "Padrão oficial"
│   ├── modelRules.ts (+ .test.ts)                         # + harness na criação, instructor_mode e filtro de perfis
│   ├── ModelFormDialog.tsx (+ .test.tsx)                  # + seletores harness (criação) e instructor_mode
│   ├── ModelCatalog.tsx (+ .test.tsx)                     # + botão Testar por modelo com perfil
│   ├── ModelDeleteDialog.tsx (+ .test.tsx)                # + confirmação quando used_in_settings=true
│   └── GlobalSettingsForm.tsx (+ .test.tsx)               # + seção Saídas estruturadas, seletor + botão Testar antes/depois de salvar
├── components/agents/                                     # filtro model.harness === 'claude' no seletor de modelo do Agente
└── components/usage/
    └── UsageFilters.tsx (+ .test.tsx)                     # + SOURCE_LABELS.backend = 'Plataforma'

mcp-server/
├── agentic_mcp/tools/
│   ├── read.py                                            # + instructor_mode em list_models e nota sobre harness="claude" para agentes
│   └── config.py                                          # + descrição clara de compatibilidade em create_agent/update_agent
└── tests/                                                 # + cobertura de list_models atualizado
```

**Structure Decision**: Mantém a separação existente de quatro pacotes. Toda integração com `instructor` e `litellm` fica isolada em `backend/app/services/structured_output.py`, de modo que `discover.py`, `epic_execution.py`, `orchestrator.py` e `api/v1/settings.py` dependem apenas de funções tipadas de alto nível, enquanto o `runner` permanece livre de dependências externas novas.

## Sequência de Implementação Sugerida

1. **Fundação de Dados e Cadastros (`US-03` parte 1)**:
   - Dependências `instructor` e `litellm` no `backend/pyproject.toml`; enums, modelos SQLAlchemy e migração `0030_structured_output_recovery`.
   - Regras de `ProviderProfile` (7 provedores, URL condicional, bloqueio `409`), `ModelCatalogEntry` (`harness="litellm"`, `instructor_mode`, vínculo com `AppSettings`), `Agent` (`harness == "claude"`) e `AppSettings` (`structured_output_model_id` + `reset`).
2. **Serviço Central `structured_output`, Consumo e Diagnóstico (`US-03` parte 2 + `US-04`)**:
   - `backend/app/services/structured_output.py` (`ExtractedResult[T] | UnrecoverableOutput`, resolução de modelo e modo, redaction, timeout).
   - `usage.record_backend_usage_safely` (`UsageSource.BACKEND`, estágio `structured_fallback`) e endpoint `POST /api/v1/settings/structured-output/test`.
3. **Recuperação no `runner` e Cadeia de Handoff (`US-01`)**:
   - `{session_flags}` e retry `--resume` somente leitura no `runner/agentic_runner/executor.py`, preservação de `output` + `merge_usage` + `commit_hash`.
   - Fallback de `HandoffContent` e falha limpa pós-fallback em `backend/app/services/orchestrator.py`.
4. **Recuperação de Envelopes no `backend` (`US-02`)**:
   - Integração em `discover.py` (`close`, `tech_close` antes de `apply_decisions`, e `chat` seletivo com `looks_like_json_attempt`) e `epic_execution.py` (`generate_cards`).
5. **Frontend e MCP (`US-03` + `US-04` UI)**:
   - Atualização de formulários/tabelas de Perfis, Modelos, Configurações Globais (com botão de teste nos dois pontos), filtro de modelos em Agentes, `UsageFilters` (`Plataforma`) e descrições no `mcp-server`.
6. **Fechamento**:
   - Execução completa das suítes (`pytest`, `mypy`, `vitest`, `tsc`), atualização do grafo (`graphify update .`) e validação pelo [quickstart.md](quickstart.md).

## Riscos e Mitigações

| Risco | Mitigação |
|---|---|
| Modelos de raciocínio ou provedores via OpenRouter rejeitarem `tool_choice` forçado. | Modo `auto` usa `MD_JSON` em `openrouter`/`openai_compatible`, `JSON` em `gemini`/`deepseek`/`ollama` e `TOOLS` em `anthropic`/`openai`, com override manual por modelo + botão "Testar extração estruturada". |
| Telemetria ou logs verbosos do `litellm` vazarem metadados ou tokens. | Configurar `litellm.telemetry = False` e `litellm.suppress_debug_info = True` na carga do módulo e passar toda mensagem de erro por `redact(..., token)`. |
| Agente com escrita modificar o worktree durante o retry `--resume` de handoff. | O retry aplica obrigatoriamente `read_only_tool_flags` e `workspace_guard.snapshot`/`restore`. |
| Modelo normalizador inventar PRD/decisões/cards diante de resposta vazia do agente. | Envelope discriminado obrigatório `ExtractedResult[T] \| UnrecoverableOutput` com `temperature=0` e testes dedicados para `SC-002`. |

## Complexity Tracking

Nenhuma violação da Constituição — seção não aplicável.
