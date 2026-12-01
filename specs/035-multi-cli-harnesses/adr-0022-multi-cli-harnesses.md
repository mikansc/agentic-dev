# ADR-0022: Suporte Extensível a Múltiplos Harnesses CLI e Protocolo Runner v10 (Retrocompatível com v9)

- **Status**: Proposed
- **Date**: 2026-12-01
- **Feature**: `035-multi-cli-harnesses`

## Contexto

Até a feature 034 (`034-structured-output-recovery`), a plataforma distinguia apenas dois valores em `ModelHarness`: `claude` (executado via CLI `claude` no Runner) e `litellm` (executado via API direta no backend). Tanto o `Executor` do Runner quanto as validações do catálogo, perfis de provedor, agentes e roteamento assumiam que todo agente CLI rodava exclusivamente `claude -p --output-format stream-json`, com flags `--allowedTools`/`--disallowedTools`, parser de eventos do Claude Code e credenciais `ANTHROPIC_*`.

Precisamos suportar múltiplos harnesses de linha de comando pré-cadastrados em código (começando por `agy`, Antigravity CLI), mantendo o mínimo de configuração na mão do usuário (nenhum painel de cadastro de harness, nenhuma pergunta nova no `agentic-runner setup`) e preservando máxima compatibilidade com Runners em operação.

## Decisões

1. **Registro declarativo em código (`HARNESS_REGISTRY`) + `GET /api/v1/harnesses`**:
   - Cada harness é definido em código no Backend (`id`, `label`, `description`, `kind`, `profile_policy`, `allowed_providers`, `env_mapping`, `supports_structured_output`).
   - O Frontend consome `GET /api/v1/harnesses` dinamicamente, eliminando listas fixas em `modelRules.ts` e permitindo adicionar futuros harnesses CLI sem alterar a UI.
   - `ModelCatalogEntry.harness` permanece o ponto único onde o usuário escolhe o harness (imutável após criação); `Agent` continua selecionando apenas `model_id` (`None` permanece `claude`).

2. **Alteração de schema (`0032_multi_cli_harnesses`)**:
   - A restrição `UNIQUE(identifier)` de `model_catalog` é substituída por `UNIQUE(harness, identifier)` (`uq_model_catalog_harness_identifier`), mantendo `UNIQUE(title)`.
   - Lookups em `provider_profiles.py`, `structured_output.py` e `usage.py` passam a qualificar por `(harness, identifier)` ou `model_id`.

3. **Protocolo WebSocket v10 com retrocompatibilidade v9**:
   - `PROTOCOL_VERSION = 10` no Runner; `MIN_RUNNER_PROTOCOL_VERSION = 9` no Backend (não derruba runners v9).
   - `RUNNER_REGISTER` e `RUNNER_REPOS` (na resposta ao `RUNNER_RESCAN`) ganham campo aditivo `harnesses: list[str] | None = None`. Runners v9 sem o campo são tratados como `frozenset({"claude"})`.
   - `StepSpec` e `Agent.snapshot()` ganham campo aditivo `harness: str = "claude"`.

4. **Detecção automática no Runner e roteamento fail-fast**:
   - O Runner detecta automaticamente os binários disponíveis no `PATH` (`shutil.which`) no registro e no `RUNNER_RESCAN`.
   - O `ConnectionManager` exige `required_harnesses(steps) <= conn.harnesses` (passos com `Agent.command` não exigem harness).
   - Quando há runner online mas nenhum suporta todos os harnesses exigidos, o despacho falha imediatamente com erro em PT-BR (sem travar em `queued`). Quando há runner compatível sem o clone, `waiting_clone` oferece apenas máquinas compatíveis.

5. **Arquitetura de adaptadores no Runner (`runner/agentic_runner/harnesses/`)**:
   - `ClaudeAdapter` preserva 100% do comportamento atual (incluindo `--agent-command`).
   - `AgyAdapter` encapsula a sintaxe `agy --output-format stream-json ... -p <prompt>`, tradução best-effort de `CommandPolicy` e bloqueios MCP via `--settings` + `--sandbox`/`--mode accept-edits` (sem `--mode plan`), parser `AgyOutputParser` normalizado para `RunUsage`, e detecção de `SessionNotFound` tanto por stderr quanto por divergência de `conversation_id` em saída com código 0.
   - `WorkspaceGuard` continua obrigatório em toda execução `can_write = False` para todos os harnesses.

## Consequências

- **Positivas**: Zero configuração extra no setup do Runner; atualização gradual sem desconectar runners v9; adicionar um 3º harness CLI (ex.: `codex`, `gemini`) reduz-se a uma entrada no `HARNESS_REGISTRY` e um novo módulo em `runner/agentic_runner/harnesses/`.
- **Trade-offs**: Harnesses terceiros cujas CLIs tenham semântica de permissões distinta do Claude Code operam com tradução best-effort apoiada pelo `WorkspaceGuard` (o qual reverte alterações locais em git, mas depende da política nativa da CLI para bloquear efeitos externos de rede).
