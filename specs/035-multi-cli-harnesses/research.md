# Research: Suporte Extensível a Múltiplos Harnesses CLI

**Feature**: `035-multi-cli-harnesses` | **Date**: 2026-12-01

Este documento consolida todas as decisões técnicas de fase 0 e os fatos verificados no código existente e na CLI local do `agy` (`1.5.18`), resolvendo qualquer ambiguidade antes do design de dados e contratos.

---

## R1 — Registro declarativo de harnesses no Backend e fonte única para o Frontend

- **Decision**: Criar um módulo central `backend/app/core/harnesses.py` (ou `backend/app/services/harnesses.py`) com um registro imutável em código (`HARNESS_REGISTRY: dict[str, HarnessSpec]`) contendo todas as definições pré-cadastradas (`claude`, `agy`, `litellm`) e expô-lo via `GET /api/v1/harnesses` (autenticado para qualquer usuário logado, assim como `GET /api/v1/models`). `ModelHarness` em `backend/app/models/enums.py` passa a incluir `AGY = "agy"` (ou validação diretamente contra o registro).
- **Rationale**:
  - Hoje o Frontend duplica `HARNESS_OPTIONS`, `compatibleProfiles()` e `providerProfileError()` em `frontend/src/components/settings/modelRules.ts`, enquanto o Backend duplica as mesmas checagens espalhadas em `model_catalog.py`, `provider_profiles.py`, `agents.py`, `app_settings.py` e `structured_output.py`.
  - Um `HarnessSpec` declarativo centraliza:
    - `id: str` (`"claude"`, `"agy"`, `"litellm"`)
    - `label: str` (ex.: `"CLI Claude + Plataforma"`, `"CLI Antigravity (agy)"`, `"Exclusivo da Plataforma (API)"`)
    - `description: str` (texto auxiliar exibido no `ModelFormDialog`)
    - `kind: Literal["cli", "api"]`
    - `profile_policy: Literal["none", "optional", "required"]`
    - `allowed_providers: tuple[ProviderKind, ...] | None` (`None` = todos; `()` = nenhum; `(ProviderKind.ANTHROPIC,)` = só Anthropic)
    - `env_mapping: dict[str, str]` (ex.: `{"base_url": "ANTHROPIC_BASE_URL", "token": "ANTHROPIC_AUTH_TOKEN"}` para `claude`, `{}` para `agy` e `litellm`)
    - `supports_structured_output: bool` (`True` para `claude` e `litellm`, `False` para `agy`)
  - Com `GET /api/v1/harnesses`, adicionar um futuro harness CLI (ex.: `codex` ou `gemini`) exige zero alterações estruturais na UI web (atendendo SC-006 e FR-003).
- **Alternatives considered**:
  - *Manter constantes estáticas no Frontend*: rejeitada por duplicar regras de negócio e exigir edição de UI a cada novo harness.
  - *Persistir harnesses em tabela do banco com CRUD administrativo*: explicitamente fora de escopo (cadastro em código, mínimo de configuração para o usuário).

---

## R2 — Unicidade `(harness, identifier)` no Catálogo de Modelos e desambiguação de lookups

- **Decision**: Substituir a restrição única global `UNIQUE(identifier)` da tabela `model_catalog` por uma restrição composta `UNIQUE(harness, identifier)` na migração Alembic `0031_multi_cli_harnesses.py` (mantendo `UNIQUE(title)`). Atualizar todos os pontos que buscam `ModelCatalogEntry` por `identifier` para qualificar por `harness` (ou preferir `model_id`):
  1. `backend/app/services/model_catalog.py`: `_ensure_free()` verifica colisão de `(harness, identifier)` e `title`.
  2. `backend/app/services/provider_profiles.py`: `agent_envs()` recebe pares `(harness, identifier)` (em vez de filtrar fixo por `ModelHarness.CLAUDE`) e consulta `HARNESS_REGISTRY[harness].env_mapping` para montar `agent_env` apenas para harnesses que declaram `env_mapping`.
  3. `backend/app/services/structured_output.py`: `resolve_structured_model()` aceita `agent_harness: str | None = None` quando cai no fallback por `agent_model_identifier`, filtrando por `ModelCatalogEntry.harness == effective_harness` e verificando `HARNESS_REGISTRY[entry.harness].supports_structured_output`.
  4. `backend/app/services/usage.py`: resolução de preços do catálogo (`_catalog_prices`) prioriza `(harness, identifier)` usando o `harness` salvo no `agent_snapshot` da execução (com fallback seguro por `identifier` único para execuções legadas sem `harness` no snapshot ou modelos subagentes reportados pelo CLI).
- **Rationale**:
  - Harnesses distintos podem expor o mesmo identificador de modelo (ex.: `gemini-2.5-pro` em `litellm` e em um CLI, ou `claude-sonnet-5-5` em `claude` e em `agy`). Sem unicidade composta, o administrador ficaria bloqueado ao cadastrar o mesmo modelo para dois harnesses.
  - Em SQLite (usado na suíte de testes unitários/integração com SQLAlchemy async) e PostgreSQL (produção), a migração usa `op.batch_alter_table("model_catalog")` para dropar a constraint única antiga de `identifier` e criar `uq_model_catalog_harness_identifier`.
- **Alternatives considered**:
  - *Manter `identifier` único globalmente*: rejeitada por inviabilizar o cadastro do mesmo modelo em dois harnesses distintos.
  - *Trocar chave de referência de `usage` para `model_id` exclusivo*: insuficiente sozinha porque um run do Claude Code pode reportar submodelos em `modelUsage` que não são o `model_id` principal do agente; combinar `harness` do snapshot com lookup por `(harness, identifier)` resolve ambos os casos.

---

## R3 — Protocolo WebSocket v10 com retrocompatibilidade estrita para Runners v9

- **Decision**: Introduzir `RUNNER_PROTOCOL_VERSION = 10` no Runner e `MIN_RUNNER_PROTOCOL_VERSION = 9` no Backend (em vez de recusar v9 no handshake):
  - **`RUNNER_REGISTER` (Runner → Cloud)**: adiciona campo opcional `harnesses: list[str] | None = None`.
    - Se `protocol_version < 9`: recusado com `WS_RUNNER_OUTDATED (4426)` (inalterado).
    - Se `protocol_version == 9` (ou `harnesses is None`): o backend normaliza para `frozenset({"claude"})` — mantendo 100% dos runners v9 online e operacionais para jobs `claude`.
    - Se `protocol_version >= 10`: o backend aceita a lista de harnesses CLI reportados pelo runner (filtrando para os harnesses conhecidos da categoria `cli`, preservando ordem ordenada na exibição).
  - **`RUNNER_REPOS` (Runner → Cloud)**: adiciona campo opcional `harnesses: list[str] | None = None`.
    - Quando o runner recebe `RUNNER_RESCAN` ("Verificar agora"), reescaneia repositórios **e** re-detecta os harnesses disponíveis no `PATH`, enviando ambos em `RUNNER_REPOS(repos=..., harnesses=...)`.
    - Se `msg.harnesses is not None`, o backend atualiza `conn.harnesses` e `runner.system_info["harnesses"]` e notifica os navegadores do dono (`RUNNER_STATUS`), reavaliando a fila se novos harnesses apareceram.
  - **`StepSpec` (Cloud → Runner em `JOB_DISPATCH`, `EPIC_DISPATCH`, `DISCOVER_DISPATCH`)**: adiciona `harness: str = "claude"`.
    - Runners v9 ignoram chaves extras no `step` (pois `executor.py` lê dicionários por chave) e só recebem jobs cujo `required_harnesses <= {"claude"}`, garantindo compatibilidade total.
- **Rationale**:
  - Atende diretamente FR-015 e SC-003 (atualização gradual sem derrubar runners v9 em produção).
  - Reaproveitar o campo opcional `harnesses` em `RUNNER_REPOS` evita criar um novo tipo de mensagem separado para o `RUNNER_RESCAN`, mantendo o protocolo enxuto e atômico (repos + harnesses chegam juntos na resposta ao "Verificar agora").
- **Alternatives considered**:
  - *Recusar runners v9 na conexão (bump estrito)*: rejeitada pelo usuário em Q8 para evitar interrupção forçada de máquinas em operação.
  - *Criar evento separado `RUNNER_CAPABILITIES`*: redundante já que `RUNNER_REGISTER` e `RUNNER_RESCAN` → `RUNNER_REPOS` já cobrem exatamente os dois gatilhos decididos em Q12.

---

## R4 — Detecção automática de harnesses, roteamento no `ConnectionManager` e interação com Clones

- **Decision**:
  1. **Detecção no Runner**: função `detect_available_harnesses() -> list[str]` em `runner/agentic_runner/harnesses/registry.py` percorre os adaptadores registrados e inclui `adapter.id` quando `adapter.is_available()` retorna `True` (implementado por padrão via `shutil.which(adapter.binary) is not None`). Zero configuração em `config.toml` ou `agentic-runner setup`.
  2. **Cálculo de requisitos de harness por job**:
     ```python
     def required_harnesses(steps: Sequence[StepSpec | Mapping[str, Any]]) -> frozenset[str]:
         return frozenset(
             str(step.harness if hasattr(step, "harness") else step.get("harness") or "claude")
             for step in steps
             if not (step.command if hasattr(step, "command") else step.get("command"))
         )
     ```
     - Passos com `Agent.command` customizado não entram em `required_harnesses` (FR-016).
     - Ações de épico sem agentes (`prepare`, `update_adrs`, `finalize_pr`, `check_pr`) têm `required_harnesses = frozenset()`.
  3. **Árvore de decisão no despacho (`ConnectionManager` + `Orchestrator`)**:
     Para um `owner_id`, `project_id` e `harnesses = required_harnesses(steps)`:
     - `all_online = dispatchable_runners(owner_id)` (máquinas online não-draining)
     - Se `not all_online`: **nenhum runner online** → mantém comportamento atual (`queued` para card/épico; erro `NO_RUNNER` para Discover).
     - `compatible = [c for c in all_online if harnesses <= c.harnesses]`
     - Se `not compatible`: **há máquina online, mas nenhuma tem todos os harnesses exigidos** → falha rápida imediata com erro claro em PT-BR listando os harnesses ausentes (ex.: `"Nenhum runner online possui o harness necessário: agy. Instale o CLI correspondente ou conecte um runner compatível e clique em 'Verificar agora'."`).
       - Card → `CardStatus.FAILED`, `last_error = ...`, `current_job_id = None`, `queued_at = None`, broadcast imediato.
       - Épico (`generate_cards`) → `epic_execution.fail_queued_job(epic, error)`, broadcast imediato.
       - Discover → `_fail_discover_job(..., error)`, broadcast imediato.
     - `serving_compatible = [c for c in compatible if c.serves(project_id)]`
     - Se `not serving_compatible`: **há máquina online compatível com os harnesses, mas nenhuma delas tem o clone do projeto**:
       - Se existir alguma máquina online *incompatível* que já tem o clone e nenhuma compatível sem clone? Não — se `compatible` é não-vazio e `serving_compatible` é vazio, então TODAS as máquinas em `compatible` não têm o clone! Logo entra em `waiting_clone` oferecendo **somente** as máquinas de `compatible` no `CloneConfirmationRead` (passando `required_harnesses` para `clone_service.open_for_dispatch()` / filtrando `machines` por `harnesses <= conn.harnesses`).
       - Nota de borda: se o usuário possui 2 máquinas — Máquina A (clone + só `claude`) e Máquina B (sem clone + `claude, agy`) — um job `agy` encontra `compatible = [B]`, `serving_compatible = []`, e oferece clonar na Máquina B (nunca na Máquina A!).
     - Se `serving_compatible` é não-vazio: escolhe a menos ocupada com slot livre (ou `waiting_slot` se todas as `serving_compatible` estiverem com slots cheios).
- **Rationale**:
  - Resolve de forma limpa, determinística e sem estados zumbis todos os casos de Q4, Q6 e US3 (cadeias mistas, máquina sem harness, máquina compatível sem clone, máquina antiga v9).
- **Alternatives considered**:
  - *Filtrar clone antes de harness*: quebraria o cenário Máquina A (com clone, sem `agy`) + Máquina B (sem clone, com `agy`), falhando em vez de oferecer clonar na Máquina B, ou pior, oferecendo clonar na Máquina A que não roda `agy`. Filtrar `compatible` (por harness) antes de verificar clone resolve ambos os cenários com elegância.

---

## R5 — Arquitetura modular de adaptadores no Runner (`runner/agentic_runner/harnesses/`)

- **Decision**: Extrair toda a lógica específica de CLI hoje embutida em `runner/agentic_runner/executor.py` e `runner/agentic_runner/tools/agent_output.py` para um pacote `runner/agentic_runner/harnesses/`:
  - `base.py`:
    - Protocolo `OutputParser`: interface comum consumida pelo `Executor` (`mode`, `output`, `usage`, `error_text`, `session_id`, `has_result`, `is_error`, `skills_called`, `permission_denials`, `feed(line: str) -> str | None`, `session_not_found_detected: bool`).
    - Classe base/protocolo `HarnessAdapter`:
      - `id: str`
      - `binary: str`
      - `allowed_env_keys: tuple[str, ...]`
      - `secret_env_keys: tuple[str, ...]`
      - `is_available() -> bool` (`shutil.which(self.binary) is not None`)
      - `build_command(step, prompt, policy, *, session_id=None, force_read_only=False, discover=False, command_override=None) -> str`
      - `supports_resume(step, *, command_override=None) -> bool`
      - `create_parser(cwd: Path, *, model: str | None = None, expected_session_id: str | None = None) -> OutputParser`
      - `is_session_not_found(stderr: str, parser: OutputParser | None, requested_session_id: str | None) -> bool`
  - `claude.py`: `ClaudeAdapter` + `ClaudeOutputParser` (preserva 100% do código atual de `AgentOutputParser`, `DEFAULT_AGENT_COMMAND`, `DISCOVER_AGENT_COMMAND`, `read_only_tool_flags`, `write_tool_flags`, `AGENT_ENV_ALLOWED`, `SESSION_NOT_FOUND`, e suporte ao `--agent-command` / `discover_command` override).
  - `agy.py`: `AgyAdapter` + `AgyOutputParser` (detalhado em R6).
  - `registry.py`: `HARNESS_ADAPTERS: dict[str, HarnessAdapter]`, `get_adapter(harness_id: str) -> HarnessAdapter`, `detect_available_harnesses() -> list[str]`.
- **Escape hatch (`Agent.command`)**:
  - Quando `step.get("command")` está preenchido, o `Executor` continua executando `str(step["command"])` diretamente sem exigir disponibilidade do binário do harness, usando `AgentOutputParser` (que cai automaticamente em modo `"raw"` para saídas não-stream-json) e sem `session_id` resume.
  - A opção `--agent-command` da CLI do runner (`Executor.agent_command` / `discover_command`) é repassada exclusivamente ao `ClaudeAdapter` (FR-016).
- **Rationale**:
  - Isola completamente diferenças entre CLIs (flags, JSON schema, formato de erro, redação de segredos) para que `Executor` fique agnóstico de harness.
  - Mantém 100% da suíte de testes existente do `runner` passando sem quebrar assinaturas públicas (`AgentOutputParser` continua exportado em `agent_output.py` como alias/classe base).

---

## R6 — Contrato empírico do adaptador `agy` (verificado localmente contra `agy 1.5.18`)

Executamos testes reais contra `agy 1.5.18` instalado neste ambiente e consultamos a documentação oficial de permissões da Antigravity CLI. Fatos confirmados:

1. **Sintaxe de invocação não interativa**:
   - `-p` / `--print` no `agy` **consome o argumento seguinte como prompt** (diferente do `claude -p ... -- <prompt>`). Passar `--output-format` logo após `-p` causa erro (`-p took "--output-format" as its prompt`).
   - Comando validado:
     ```text
     agy --output-format stream-json [--model <id>] [--resume <session_id>] [--mode <mode>] [--sandbox] [--settings <inline-json>] -p <prompt>
     ```
     (todo argumento escapado com `shlex.join([...])`, sem risco de injection; validação `not model.startswith("-")` mantida).
   - **Nota sobre `--mode plan`**: verificado empiricamente que `--mode plan` injeta o slash command `/plan` (`expanded_commands: [{"name":"plan","type":"system"}]`), alterando o comportamento do agente para gerar planos em vez de responder diretamente ao prompt (ex.: envelopes JSON de Discover/Handoff). Portanto, **NÃO usar `--mode plan`** no adaptador `agy`!

2. **Tradução best-effort de permissões via `--settings <json>` + `--mode` + `--sandbox` + `WorkspaceGuard`**:
   - O motor de permissões do `agy` aceita `--settings '<json>'` efêmero por sessão (nunca gravado em `~/.gemini/antigravity-cli/settings.json`) com precedência **`Deny > Ask > Allow`** e sintaxe `action(target)`:
     - Ações: `command(...)`, `read_file(...)`, `write_file(...)`, `mcp(...)`.
   - **Modo somente leitura (`can_write=False` ou `force_read_only=True` ou Discover)**:
     - `--sandbox` (restringe comandos de terminal ao sandbox) + `--settings` contendo:
       - `permissions.allow`: `["mcp(agentic-dev)", "read_file(*)", *[f"command({p} *)" and f"command({p})" for p in read_allow_with_rtk]]`
       - `permissions.deny`: `["write_file(*)", *denied_mcp_rules, *[f"command({p} *)" and f"command({p})" for p in read_deny_with_rtk]]`
         - Onde `denied_mcp_rules` inclui `mcp(agentic-dev:delete_card)`, `mcp(agentic-dev:delete_agent)`, `mcp(agentic-dev:archive_epic)` e, no Discover, regras de deny para todas as tools `*idea*` (`mcp(agentic-dev:*idea*)`).
     - **`WorkspaceGuard`** continua obrigatório no `Executor` ao redor de toda execução `can_write=False`, revertendo qualquer alteração residual no git worktree e emitindo aviso `write_attempt` (FR-012, SC-005).
   - **Modo escrita (`can_write=True` e não `force_read_only`)**:
     - `--mode accept-edits` (auto-aprova criação/edição de arquivos dentro do worktree) + `--settings` contendo:
       - `toolPermission: "always-proceed"` (ou `permissions.allow: ["command(*)", "write_file(*)", "read_file(*)", "mcp(agentic-dev)"]`) combinado com `permissions.deny` explícito para as ferramentas MCP destrutivas (`delete_card`, `delete_agent`, `archive_epic`) e os prefixos de `policy.write_deny` (como `Deny > Allow`, os bloqueios sempre vencem!).
     - Se `agy` reportar negações em erros de tool ou output, são registradas de forma não-destrutiva.

3. **Schema NDJSON (`--output-format stream-json`) verificado em execução real**:
   - **Init**:
     ```json
     {"event":"init","conversation_id":"<uuid>","init":{"cwd":"...","tools":[...],"permission_mode":"..."}}
     ```
     → captura `session_id = conversation_id`.
   - **Texto do agente (`step_type == "agent_response"`)**:
     ```json
     {"event":"step_update","step_update":{"conversation_id":"...","step_index":1,"state":"ACTIVE","step_type":"agent_response","text_delta":"..."}}
     {"event":"step_update","step_update":{"conversation_id":"...","step_index":1,"state":"DONE","step_type":"agent_response","text_delta":"\n","duration_seconds":9.13,"usage":{"input_tokens":14022,"output_tokens":627,"thinking_tokens":625,"cache_read_tokens":0,"total_tokens":14649}}}
     ```
     → transmite `text_delta` para o log ao vivo (sem duplicar), acumula texto e grava um `RunStep` por `step_index` (com `model = configured_model or "agy"`, `input_tokens`, `output_tokens`, `cache_read_tokens`, `cache_write_tokens=0`, `text_chars`). Note que `total_tokens = input_tokens + output_tokens` (`output_tokens` já inclui `thinking_tokens` e `cache_read_tokens` vem separado — semântica idêntica ao `RunUsage` atual!).
   - **Chamada de ferramenta (`step_type == "tool"`)**:
     ```json
     {"event":"step_update","step_update":{"conversation_id":"...","step_index":2,"state":"ACTIVE","step_type":"tool","tool_name":"run_command","tool_info":{"name":"run_command","parameters":{"CommandLine":"rtk ls -A"}}}}
     ```
     → na primeira aparição (`ACTIVE`, deduplicado por `step_index`), emite `⚙ {tool_name}\n` no log ao vivo e anexa `{name, target}` ao último `RunStep` (estendendo `step_summary.py` para mapear ferramentas do `agy`: `run_command`→`CommandLine`, `view_file`/`read_file`→`Path`/`AbsolutePath`, `write_to_file`/`write_file`/`replace_file_content`/`multi_replace_file_content`/`edit_file`→`TargetFile`/`Path`, `list_dir`/`find_by_name`/`grep_search`→`DirectoryPath`/`SearchDirectory`/`SearchPath`).
   - **Resultado final (`event == "result"`)**:
     ```json
     {"event":"result","result":{"conversation_id":"...","status":"SUCCESS","response":"26\n","duration_seconds":35.661011,"num_turns":1,"usage":{"input_tokens":19677,"output_tokens":1595,"thinking_tokens":1498,"cache_read_tokens":24837,"total_tokens":21272}}}
     ```
     → define `has_result = True`, `_result = response`, `is_error = (status.upper() != "SUCCESS")`, e `_final_usage` no formato `RunUsage`:
     - `state = "complete"` (ou `"partial"` a partir dos `step_update` caso o processo seja cancelado/interrompido antes do `result`)
     - `input_tokens`, `output_tokens`, `cache_read_tokens`, `cache_write_tokens = 0`
     - `cost_usd = None` (aciona automaticamente `COST_CALCULATED` no backend usando `input_price_per_mtok`/`output_price_per_mtok` do catálogo)
     - `duration_ms = int(round(duration_seconds * 1000))`
     - `num_turns`
     - `models = [{"model": configured_model or "agy", "input_tokens": ..., "output_tokens": ..., "cache_read_tokens": ..., "cache_write_tokens": 0, "cost_usd": None}]`

4. **Detecção crítica de sessão inexistente no `--resume`**:
   - Verificado empiricamente: ao contrário do `claude` (que retorna exit code ≠ 0 com `"No conversation found"`), `agy --resume <uuid-inexistente>` imprime `warning: conversation "<uuid>" not found` no stderr, **cria uma nova conversa com outro `conversation_id`** e retorna **exit code 0**!
   - **Mitigação obrigatória**: `AgyAdapter.is_session_not_found()` verifica **ambos**:
     1. `re.search(r'conversation\s+"[^"]+"\s+not found', stderr, re.IGNORECASE)` no stderr, **e/ou**
     2. `requested_session_id is not None and parser.session_id is not None and parser.session_id != requested_session_id`.
   - No `Executor`, tanto em `_discover_attempt()` quanto em `_retry_handoff()`, essa verificação roda **mesmo quando `_run_agent()` termina com código 0** (ou ainda melhor: pode interromper/descartar e lançar `SessionNotFound` assim que detectado), garantindo que o Discover nunca aceite uma resposta sem contexto e sempre refaça o turno com o histórico completo (`session_reset = True`)!

- **Alternatives considered**:
  - *Tentar reutilizar `AgentOutputParser` único com ifs espalhados*: rejeitada porque misturaria dois schemas JSON distintos (`type` vs `event`) e dificultaria plugar um 3º harness no futuro.

---

## R7 — Invalidação de sessão no Discover ao trocar de harness

- **Decision**:
  1. `Agent.snapshot()` passa a incluir `"harness": self.model.harness if self.model is not None else ModelHarness.CLAUDE`.
  2. `backend/app/services/discover.py`: `resumed_session_id()` compara `("harness", "model", "provider_profile_id")` entre o snapshot anterior e o atual, normalizando chave `"harness"` ausente em snapshots legados como `"claude"` (assim snapshots antigos de `claude` continuam retomando normalmente com `claude`, sem reset desnecessário na primeira atualização, e qualquer troca `claude ↔ agy` invalida a sessão imediatamente!).
- **Rationale**: Uma sessão UUID gerada pelo Claude Code nunca existe no armazenamento de conversas do `agy` (e vice-versa). Invalidar preventivamente evita até mesmo a chamada desperdiçada de tentativa de resume.

---

## R8 — Governança da Constituição (ADR-0022)

- **Decision**: Como a feature altera o protocolo do Runner (v10 retrocompatível com v9) e o schema do banco de dados (`UNIQUE(harness, identifier)` em `model_catalog`), a Constituição (Seção Governance) exige um ADR formal. O plano inclui a criação de `specs/035-multi-cli-harnesses/adr-0022-multi-cli-harnesses.md` (seguindo `specs/034-structured-output-recovery/adr-0021-structured-output-recovery.md`).
