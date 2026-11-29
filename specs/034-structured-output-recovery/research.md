# Research: Recuperação e Normalização de Saídas Estruturadas Multi-Provedor

Data: 2026-11-28 | Feature: `034-structured-output-recovery` | Spec: [spec.md](spec.md)

---

## R1 — Arquitetura de recuperação em duas camadas (`runner` + `backend`)

- **Decision**: Adotar recuperação coordenada em duas camadas sem duplicar schemas Pydantic no `runner`:
  1. **Camada 1 (`runner`, apenas para `Handoff`)**: quando `extract_handoff` falhar no último passo de uma coluna com `handoff_produces=true` e houver sessão CLI retomável (`parser.session_id`, sem `command` customizado e com `{session_flags}` no template), executar **1 tentativa via `--resume`** em modo estritamente somente leitura (`WorkspaceGuard`). Se persistir inválido, concluir o job preservando `commit_hash` e `pr_url` e enviar `handoff=None` com warning `handoff_unparsed` ao `backend`.
  2. **Camada 2 (`backend`, para `Handoff` pendente e todos os `Envelopes`)**: quando o parse estrutural direto falhar em `HandoffContent`, `PrdEnvelope` (`close`), `DecisionsEnvelope` (`tech_close`), `CardsEnvelope` (`generate_cards`) ou tentativa explícita de JSON em `DiscoverTurnKind.CHAT`, acionar `Instructor` + `LiteLLM` no `backend`.
- **Rationale**: Atende simultaneamente instâncias que rodam apenas com login local da CLI `claude` no `runner` (sem API key cadastrada na nuvem, cobertas pela Camada 1 no handoff) e instâncias multi-provedor via `ProviderProfile` (cobertas pela Camada 2), mantendo o `runner` leve (stdlib apenas) e preservando os envelopes centralizados em `backend/app/services/discover_envelope.py`.
- **Alternatives considered**:
  - *Apenas `Instructor` no `backend`*: deixa desassistidas instâncias sem `ProviderProfile` (login OAuth local do `claude`) e perde o contexto completo da sessão de código quando o agente esquece totalmente de resumir riscos/decisões na mensagem final.
  - *Apenas `--resume` no `runner` (incluindo envelopes)*: exigiria embutir Pydantic e todos os schemas de Discover/Épico no `runner`, além de reabrir sessões inteiras de CLI só para consertar vírgulas ou cercas JSON.

---

## R2 — Stack no `backend`: `instructor` + `litellm` assíncrono (`acompletion`)

- **Decision**: Adicionar `instructor` e `litellm` às dependências de `backend/pyproject.toml`, encapsulados em `backend/app/services/structured_output.py` usando `instructor.from_litellm(litellm.acompletion, mode=...)` e `create_with_completion(...)`, com `litellm.telemetry = False` e `litellm.suppress_debug_info = True`.
- **Rationale**: `instructor.from_litellm(acompletion)` oferece interface assíncrona nativa compatível com FastAPI/AsyncIO, reenvio automático de `ValidationError` do Pydantic v2 (`max_retries=2`), `temperature=0`, `timeout=30.0` e `create_with_completion` retorna `(parsed_model, raw_response)`, permitindo extrair `usage` (`prompt_tokens`, `completion_tokens`, cache tokens) e custo para alimentar `UsageRecord`. Desativar telemetria do LiteLLM evita tráfego externo indesejado.
- **Alternatives considered**:
  - *SDKs individuais (`openai` + `anthropic` + `google-genai`) sem `litellm`*: exigiria adaptadores manuais por família de provedor; descartado por decisão explícita do usuário em favor do `litellm` como adaptador unificado.
  - *`completion` síncrono em threadpool*: desnecessário já que `litellm.acompletion` é nativo em `asyncio`/`httpx`.

---

## R3 — Mapeamento dos 7 provedores (`ProviderKind`) e regra de `base_url`

- **Decision**: Introduzir o enum `ProviderKind` (`anthropic`, `openai`, `gemini`, `deepseek`, `openrouter`, `ollama`, `openai_compatible`) em `provider_profiles.provider` (default `"anthropic"`, `NOT NULL`), com `provider_profiles.base_url` alterado para `NULL`-able no banco e validado conforme a tabela:

  | `ProviderKind` | Rótulo na UI | `custom_llm_provider` (LiteLLM) | `base_url` | Uso em `agent_envs` (`claude` CLI) |
  |---|---|---|---|---|
  | `anthropic` | Anthropic | `"anthropic"` | Opcional (`None` usa `https://api.anthropic.com`) | Permitido (`ANTHROPIC_BASE_URL` omitida se `None`, `ANTHROPIC_AUTH_TOKEN` sempre enviado) |
  | `openai` | OpenAI | `"openai"` | Opcional | Bloqueado para `harness="claude"` |
  | `gemini` | Gemini | `"gemini"` | Opcional | Bloqueado para `harness="claude"` |
  | `deepseek` | DeepSeek | `"deepseek"` | Opcional | Bloqueado para `harness="claude"` |
  | `openrouter` | OpenRouter | `"openrouter"` | Opcional | Bloqueado para `harness="claude"` |
  | `ollama` | Ollama | `"ollama_chat"` | Obrigatória (ex.: `http://localhost:11434`) | Bloqueado para `harness="claude"` |
  | `openai_compatible` | OpenAI Compatível (Custom) | `"openai"` | Obrigatória | Bloqueado para `harness="claude"` |

- **Rationale**: Passar `custom_llm_provider` explicitamente ao `litellm.acompletion(model=entry.identifier, custom_llm_provider=..., api_key=token, api_base=profile.base_url)` evita poluir `ModelCatalogEntry.identifier` com prefixos do LiteLLM (mantendo `claude --model <identifier>` intacto). Para Ollama, `"ollama_chat"` usa `/api/chat` com suporte a structured outputs/tools no LiteLLM. Perfis pré-existentes migram com `provider="anthropic"` e mantêm sua `base_url` preenchida, preservando 100% do comportamento atual.
- **Alternatives considered**:
  - *Exigir prefixo `<provider>/<model>` em `identifier`*: quebraria modelos compartilhados com `claude --model <id>` no `runner`.
  - *Lista aberta de provedores*: impediria validação determinística de `base_url` no frontend e na API (`Clarifications Q1`).

---

## R4 — Modos de extração (`InstructorMode`) e heurística `auto`

- **Decision**: Adicionar `instructor_mode` (`InstructorMode`: `auto`, `tools`, `json`, `md_json`; default `"auto"`, `NOT NULL`) em `model_catalog`. Quando `instructor_mode == "auto"`, resolver o modo efetivo pelo `ProviderKind` do perfil:
  - `anthropic`, `openai` → `instructor.Mode.TOOLS`
  - `gemini`, `deepseek`, `ollama` → `instructor.Mode.JSON`
  - `openrouter`, `openai_compatible` → `instructor.Mode.MD_JSON` (máxima compatibilidade com modelos variados e modelos de raciocínio que rejeitam `tool_choice` forçado).
  Quando o administrador selecionar explicitamente `tools`, `json` ou `md_json` no modelo, o valor explícito prevalece sempre.
- **Rationale**: Modelos sob agregadores (OpenRouter) ou gateways customizados variam em suporte a function calling; colocar o override por modelo (`ModelCatalogEntry`) em vez de no perfil permite combinar modelos `TOOLS` e `MD_JSON` sob um mesmo `ProviderProfile`.
- **Alternatives considered**:
  - *Fixar `Mode.JSON` globalmente*: perde a precisão nativa de tool-use em Claude e OpenAI.
  - *Configurar modo apenas no `ProviderProfile`*: impede diferenciar modelos distintos dentro do mesmo perfil OpenRouter/Ollama.

---

## R5 — `ModelHarness` (`claude` vs. `litellm`) e travas de integridade na edição

- **Decision**: Expandir `model_catalog.harness` (`ModelHarness`: `"claude"` | `"litellm"`):
  - **`harness` é fixado na criação e somente leitura na edição** (`ModelUpdate` não altera `harness`; `Clarifications Q4`).
  - Modelos `harness="claude"` aceitam `provider_profile_id = None` ou perfil com `provider == "anthropic"`; recusar qualquer outro `provider` com `422`.
  - Modelos `harness="litellm"` exigem `provider_profile_id != None` (qualquer um dos 7 provedores); tentar criar ou editar para `provider_profile_id = None` retorna `422`.
  - `services/agents.py` (`_find_model`) recusa (`422`) associar modelos `harness != "claude"` a `Agent` de projeto, e os seletores de modelo de Agentes no frontend filtram apenas `harness === "claude"`.
  - `services/provider_profiles.py` (`update_profile`) bloqueia (`409 Conflict` com lista dos modelos afetados) alterar `provider` de `"anthropic"` para outro valor enquanto houver qualquer `ModelCatalogEntry` com `harness == "claude"` vinculado ao perfil (`Clarifications Q4`).
- **Rationale**: Garante por construção que a CLI `claude -p` no `runner` jamais receba credenciais/endpoints incompatíveis, sem exigir migração destrutiva nos modelos atuais.
- **Alternatives considered**:
  - *Permitir editar `harness` livremente*: exigiria desvincular agentes ativos em cascata e incrementaria complexidade sem ganho real.

---

## R6 — Resolução de modelo no `backend` e ciclo de vida de `AppSettings.structured_output_model_id`

- **Decision**: Adicionar `structured_output_model_id` (`UUID | None`, FK para `model_catalog.id` com `ondelete="SET NULL"`) em `app_settings`:
  - **Ordem de resolução em runtime**:
    1. Se `app_settings.structured_output_model_id` estiver definido, carregar esse `ModelCatalogEntry` + seu `ProviderProfile`.
    2. Caso contrário, se a execução possuir identificador/ID de modelo do agente no catálogo com `provider_profile_id != None`, usar esse `ModelCatalogEntry` + `ProviderProfile`.
    3. Caso contrário, retornar `None` (normalização do `backend` inativa; falha limpa com o erro original de parse).
  - **Regras de escrita e integridade (`Clarifications Q2`)**:
    - `PUT /api/v1/settings` valida que `structured_output_model_id` (quando não nulo) existe em `model_catalog` e possui `provider_profile_id != None` (`422` caso contrário).
    - `POST /api/v1/settings/reset` limpa `structured_output_model_id = None` junto aos demais campos.
    - `PATCH /api/v1/models/{id}` bloqueia (`409 Conflict`) limpar `provider_profile_id = None` se o modelo estiver selecionado em `app_settings.structured_output_model_id`.
    - `GET /api/v1/models/{id}/usage` e `DELETE /api/v1/models/{id}` tratam o vínculo em `app_settings` como **"em uso"** (expondo flag/item de uso global em `ModelUsageResponse` / exigindo `confirm_title` igual ao título e limpando `app_settings.structured_output_model_id = None` na mesma transação antes de remover o modelo).
- **Rationale**: Evita estado inválido ("modelo padrão sem perfil de provedor") e reaproveita o fluxo de confirmação digitando o título já familiar ao administrador em `ModelDeleteDialog`.
- **Alternatives considered**:
  - *`ON DELETE RESTRICT` bloqueando exclusão*: adiciona fricção desnecessária quando o admin já confirma digitando o título do modelo.

---

## R7 — Contrato anti-alucinação (`Extracted[T] | UnrecoverableOutput`) e gatilho seletivo no `Chat`

- **Decision**:
  - Para cada contrato `T` (`HandoffContent`, `PrdEnvelope`, `DecisionsEnvelope`, `CardsEnvelope`, `ChatStructuredEnvelope`), envolver o `response_model` do `Instructor` num modelo discriminado por `outcome`:
    - `ExtractedResult[T]`: `outcome: Literal["extracted"]`, `data: T`
    - `UnrecoverableOutput`: `outcome: Literal["unrecoverable"]`, `reason: NonEmptyStr`
  - Prompt de sistema com temperatura `0`: proíbe estritamente inventar requisitos, decisões, cards, opções ou fatos; em `HandoffContent`, autoriza preencher `decisions=[]`, `pending=[]`, `risks=[]` **somente** quando houver resumo substantivo real do trabalho realizado no texto bruto; para textos vazios, recusas ou respostas sem substância mínima, exige `outcome="unrecoverable"`.
  - **Heurística seletiva em `DiscoverTurnKind.CHAT` (`FR-007`, `SC-004`)**: acionar o normalizador apenas quando `parse_envelope(output, CHAT)` retornar `None` **e** o texto contiver tentativa explícita de estrutura JSON: presença de bloco cercado ```` ```json ```` ou texto cujo conteúdo aparado comece com `{` (ou contenha um objeto JSON com chave `"type"` / `"questions"`). Respostas conversacionais comuns em Markdown puro não contêm esses marcadores e passam direto com **zero** chamadas ao normalizador.
- **Rationale**: Impede que o schema obrigatório force o LLM a fabricar PRDs/cards fictícios em respostas de erro (`SC-002`) e garante latência zero no chat comum (`SC-004`).
- **Alternatives considered**:
  - *Passar `response_model=T` direto sem união `UnrecoverableOutput`*: força alucinação sempre que o texto de entrada não contém os dados obrigatórios.

---

## R8 — Fronteira entre falha estrutural de formato e regra de negócio pós-leitura (`FR-006`)

- **Decision**: O normalizador atua exclusivamente como fallback de `parse_envelope`, `parse_cards_envelope` e extração de `HandoffContent`. Assim que um objeto Pydantic estruturalmente válido é obtido (seja no parse direto ou no fallback do `Instructor`), validações semânticas subsequentes dependentes do estado do banco — como `epic_technical.apply_decisions(session, idea, envelope)` verificando resumo obrigatório na rodada inicial ou escopo de revisão — executam uma única vez e, se falharem, encerram o turno com o erro de negócio sem chamar o normalizador (`Clarifications Q5`).
- **Rationale**: O normalizador é uma função pura sobre o texto bruto da resposta; ele não deve reescrever decisões de domínio nem mascarar violações de escopo do agente técnico.
- **Alternatives considered**:
  - *Realimentar erros de `apply_decisions` no `Instructor`*: violaria `FR-008` ao induzir o normalizador a inventar resumos ou suprimir decisões sem contexto do repositório.

---

## R9 — Retry `--resume` somente leitura no `runner` (`Frente B`)

- **Decision**:
  - Adicionar `{session_flags}` a `DEFAULT_AGENT_COMMAND` em `runner/agentic_runner/executor.py`:
    `"claude -p --output-format stream-json --verbose {model_flags} {tool_flags} {session_flags} -- {prompt}"`
    (mantendo retrocompatibilidade em `render_command`: templates customizados sem `{session_flags}` continuam renderizando normalmente na execução principal e reportam que não suportam `--resume`).
  - Quando `is_last_step(job, step)` e `job.get("produce_handoff")` e `extract_handoff(parser.output)` levantar `HandoffError`:
    1. Verificar se `parser.session_id` está presente, `not step.get("command")` e `"{session_flags}" in self.agent_command`.
    2. Se elegível, executar **1 tentativa de retomada** usando `read_only_tool_flags(self.policy)` + `workspace_guard.snapshot` / `workspace_guard.restore` (mesmo quando `step.get("can_write")` for `True`!), enviando prompt curto com o erro exato (`Invalid handoff: <exc>`) e `HANDOFF_INSTRUCTION`.
    3. Mesclar consumo via `merge_usage(parser.usage, retry_parser.usage)`.
    4. Se `extract_handoff(retry_parser.output)` tiver sucesso: preservar a resposta original compondo `combined_output` (`parser.output` + `\n\n` + bloco `<handoff>` extraído/reparado), adicionar warning `{"code": "handoff_retried", "detail": str(exc)}` e retornar `{"handoff": extracted}`.
    5. Se `SessionNotFound`, comando inelegível ou segunda falha de `HandoffError`: **não** levantar `AgentFailed` no `runner`; adicionar warning `{"code": "handoff_unparsed", "detail": str(last_exc)}` e concluir o passo com `handoff=None`, permitindo que `run_card_job` capture `commit_hash = await git.head_commit(path)` e envie `JOB_FINISHED(status="success", commit_hash=...)` para avaliação final do `backend`.
- **Rationale**: Preserva `commit_hash`, `pr_url` e o texto completo da 1ª resposta (`FR-002`, `FR-003`, `FR-004`, `SC-003`), impedindo que o agente faça novos commits/edições durante a correção do handoff.
- **Alternatives considered**:
  - *Reexecutar com `can_write=True`*: risco de commits colaterais ou alterações não testadas apenas para responder ao prompt de handoff.

---

## R10 — Protocolo WebSocket `v9` retrocompatível e fechamento de Handoff no `orchestrator`

- **Decision**: Manter `PROTOCOL_VERSION = 9` sem corte seco (`4426`):
  - `AgentRunFinished` já possui `handoff: dict[str, Any] | None = None`, `output: str` e `warnings: list[RunWarning]`.
  - Em `orchestrator._finish_card_job`: quando `column.handoff_produces` for verdadeiro e o último `AgentRun` do job não tiver `produced_handoff`:
    1. Tentar `structured_output.normalize_handoff(session, last_run)` sobre `last_run.output`.
    2. Se extrair `HandoffContent` válido: gravar `last_run.produced_handoff`, anexar warning `{"code": "handoff_normalized", "detail": ...}` em `last_run.warnings`, gravar `UsageRecord` (`UsageSource.BACKEND`), criar `CardHandoff` (`HandoffOrigin.AGENT`) e prosseguir com `auto_advance` / `READY_FOR_REVIEW`.
    3. Se `UnrecoverableOutput`, erro/timeout ou modelo indisponível: atualizar `last_run.status = AgentRunStatus.FAILED`, `last_run.error = f"Invalid handoff: {reason}"`, marcar `card.status = CardStatus.FAILED` e `card.last_error = last_run.error` (mantendo `card.commit_hash` e `card.pr_url` já gravados no início de `_finish_card_job`), fazer broadcast de `last_run` e `card`, e não avançar de coluna (`FR-015`).
  - **Bônus de compatibilidade com runner `v9` antigo**: caso um runner `v9` ainda não atualizado falhe o job apenas por `Invalid handoff:` no último passo (enviando `output` preenchido em `AgentRunFinished`), a atualização do runner habilita `--resume` + preservação de `commit_hash` sem exigir bump de protocolo.
- **Rationale**: Zero downtime de runners conectados (`FR-016`) e segurança garantida mesmo em deploy parcial (um backend antigo já recusa avançar card quando `produced_handoff is None`).
- **Alternatives considered**:
  - *Subir para `v10` com desconexão `4426`*: rejeitado na entrevista por derrubar runners ativos sem necessidade estrutural no payload WS.

---

## R11 — Registro de consumo (`UsageSource.BACKEND`) e cálculo de custo

- **Decision**:
  - Adicionar `BACKEND = "backend"` em `UsageSource` (`backend/app/models/enums.py` e `frontend/src/types/api.ts`, rótulo `"Plataforma"` em `UsageFilters.tsx`).
  - Criar função dedicada `usage_service.record_backend_usage_safely(...)` (em savepoint isolado, como `record_usage_safely`):
    - `agent_run_id = None`, `discover_turn_id = None` (permitido pela constraint `run_xor_turn`).
    - `project_id` obrigatório, `epic_id` preenchido quando o card/turno/job pertencer a um épico.
    - `source = UsageSource.BACKEND`, `stage_kind = "structured_fallback"`, `stage_key = "structured_fallback"`, `stage_label = "Normalização estruturada"`.
    - `agent_id = None`, `agent_name = "Normalização estruturada"` (aparece claramente identificado na tabela de consumo por agente/modelo sem colidir com agentes deletados).
    - Preenche `UsageRecord` + `UsageRecordModel` + 1 `UsageRecordStep` com tokens de `raw_response.usage`; calcula `cost_usd` prioritariamente pelos preços `input_price_per_mtok` / `output_price_per_mtok` de `ModelCatalogEntry` (`cost_source = "calculated"`) ou, se o modelo não tiver preço manual no catálogo, usa `litellm.completion_cost(completion_response=raw_response)` quando disponível (`cost_source = "cli"`), marcando `UsageState.COMPLETE` se houver custo conhecido ou `UsageState.PARTIAL` se apenas tokens forem conhecidos.
- **Rationale**: Mantém 100% de compatibilidade com `summarize()`, `epic_usage()` e `list_calls()` sem alterar a estrutura das queries existentes (`SC-006`).
- **Alternatives considered**:
  - *Somar tokens dentro do `UsageRecord` do `AgentRun`*: impediria medir a taxa de acionamento do fallback e conflitaria com o momento de commit de `AGENT_RUN_FINISHED`.

---

## R12 — Diagnóstico "Testar extração estruturada" (`POST /api/v1/settings/structured-output/test`)

- **Decision**: Expor `POST /api/v1/settings/structured-output/test` (protegido por `Permission.SETTINGS_MANAGE`) recebendo `{"model_id": "<uuid>"}`:
  - Valida que o modelo existe e possui `provider_profile_id` configurado (`422` se não tiver perfil).
  - Executa `complete_structured` contra um mini-schema fixo de diagnóstico (ex.: `_ProbeSchema(status: Literal["ok"], echo: str)`) com timeout curto (`15s`) e `max_retries=1`.
  - Retorna `200 OK` tanto para sucesso quanto para falha controlada do provedor (com `ok: bool`, `effective_mode: "tools" | "json" | "md_json"`, `provider: ProviderKind`, `model_identifier: str`, `latency_ms: int`, `input_tokens: int`, `output_tokens: int`, `error: str | None` com segredos redigidos via `redact`).
  - Na UI: botão de teste na linha de cada modelo com perfil em `ModelCatalog.tsx` (`/settings/models`) e botão ao lado do `<Select>` de modelo padrão em `GlobalSettingsForm.tsx` (`/settings`), habilitado sempre que houver um modelo selecionado na caixa (mesmo antes de clicar em "Salvar") (`Clarifications Q3`). Não grava `UsageRecord`.
- **Rationale**: Permite validar credenciais, URL customizada (ex.: Ollama/proxy) e compatibilidade de `instructor_mode` em segundos (`SC-005`), retornando diagnóstico estruturado amigável na tela sem poluir métricas de projetos.
- **Alternatives considered**:
  - *Testar apenas o modelo já salvo em `AppSettings`*: impediria testar modelos destinados ao fallback por agente ou testar antes de salvar (`Clarifications Q3`).
