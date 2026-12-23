# Runner Protocol & Adapter Contract: Múltiplos Harnesses CLI

**Feature**: `035-multi-cli-harnesses` | **Date**: 2026-12-01

---

## 1. Versionamento do Protocolo WebSocket (`/ws/runners`)

- **Runner atualizado**: `PROTOCOL_VERSION = 10` (`runner/agentic_runner/client.py`).
- **Backend mínimo aceito**: `MIN_RUNNER_PROTOCOL_VERSION = 9` (`backend/app/schemas/ws_messages.py`).
  - Runners com `protocol_version < 9`: continuam recusados com close code `4426` (`WS_RUNNER_OUTDATED`).
  - Runners com `protocol_version == 9`: **aceitos normalmente**; backend assume `conn.harnesses = frozenset({"claude"})` e nunca despacha passos de outros harnesses para eles (FR-015, SC-003).
  - Runners com `protocol_version >= 10`: enviam `harnesses` explicitamente no handshake e em resposta ao `RUNNER_RESCAN`.

---

## 2. Mensagens WebSocket Alteradas (Aditivas)

### 2.1 `RUNNER_REGISTER` (Runner → Cloud)

```json
{
  "type": "RUNNER_REGISTER",
  "token": "<runner_pat>",
  "runner_name": "macbook-pro",
  "version": "0.10.0",
  "system_info": { "os": "darwin", "arch": "arm64", "python": "3.12.x", "git_version": "...", "root_dir": "..." },
  "repos": ["owner/repo"],
  "harnesses": ["agy", "claude"],
  "protocol_version": 10
}
```

- `harnesses: list[str] | None = None`:
  - Ausente (`None`) em runners v9 → interpretado pelo backend como `frozenset({"claude"})`.
  - Presente em runners v10+ → lista de IDs de harnesses CLI detectados no `PATH` no momento da conexão (pode ser `[]` se nenhum CLI estiver instalado no `PATH`). O backend filtra para IDs conhecidos com `kind == "cli"`.

### 2.2 `RUNNER_REPOS` (Runner → Cloud)

```json
{
  "type": "RUNNER_REPOS",
  "repos": ["owner/repo"],
  "harnesses": ["agy", "claude"]
}
```

- `harnesses: list[str] | None = None`:
  - Opcional: omitido em varreduras periódicas somente de repositórios (`_watch_repos`) e em runners v9.
  - **Sempre preenchido** na resposta ao `RUNNER_RESCAN` ("Verificar agora") em runners v10+, após re-executar `detect_available_harnesses()` (FR-007, Q12).
  - Quando `msg.harnesses is not None`, o backend atualiza `conn.harnesses` e `runner.system_info["harnesses"]`, emite `RUNNER_STATUS` ao dono se houve mudança, e drena a fila caso novos harnesses tenham ficado disponíveis.

### 2.3 `StepSpec` em `JOB_DISPATCH`, `EPIC_DISPATCH`, `DISCOVER_DISPATCH` (Cloud → Runner)

```json
{
  "step_index": 0,
  "agent_id": "...",
  "version": 1,
  "name": "Reviewer",
  "harness": "agy",
  "model": "gemini-4-neon-high",
  "prompt": "...",
  "skills": [],
  "command": null,
  "can_write": false,
  "chain_previous": false
}
```

- `harness: str = "claude"`:
  - Sempre enviado pelo backend; default `"claude"` no schema e no runner para retrocompatibilidade com mensagens sem o campo.
  - Quando `command` é não-nulo (`Agent.command`), o runner executa `command` diretamente sem acionar o adaptador de `harness` (FR-016).
  - `agent_env` continua omitido da serialização quando `None` (ex.: `agy` nunca recebe `agent_env`).

---

## 3. Contrato Interno dos Adaptadores no Runner (`runner/agentic_runner/harnesses/`)

### 3.1 Protocolo `OutputParser` (`base.py`)

Interface mínima consumida pelo `Executor`:

```python
class OutputParser(Protocol):
    mode: str | None
    skills_called: list[str]
    is_error: bool
    permission_denials: list[dict[str, Any]]
    session_id: str | None
    has_result: bool

    @property
    def output(self) -> str: ...
    @property
    def usage(self) -> dict[str, Any] | None: ...
    @property
    def error_text(self) -> str | None: ...
    def feed(self, line: str) -> str | None: ...
```

### 3.2 Protocolo `HarnessAdapter` (`base.py`)

```python
class HarnessAdapter(Protocol):
    id: str
    binary: str
    allowed_env_keys: tuple[str, ...]
    secret_env_keys: tuple[str, ...]

    def is_available(self) -> bool: ...

    def build_command(
        self,
        step: dict[str, Any],
        prompt: str,
        policy: CommandPolicy,
        *,
        session_id: str | None = None,
        force_read_only: bool = False,
        discover: bool = False,
        command_override: str | None = None,
    ) -> str: ...

    def supports_resume(
        self,
        step: dict[str, Any],
        *,
        command_override: str | None = None,
    ) -> bool: ...

    def create_parser(
        self,
        cwd: Path,
        *,
        model: str | None = None,
    ) -> OutputParser: ...

    def is_session_not_found(
        self,
        stderr: str,
        parser: OutputParser | None,
        requested_session_id: str | None,
    ) -> bool: ...
```

### 3.3 Comportamento de cada adaptador entregue

#### `ClaudeAdapter` (`claude.py`)
- `id = "claude"`, `binary = "claude"`
- `allowed_env_keys = ("ANTHROPIC_BASE_URL", "ANTHROPIC_AUTH_TOKEN")`, `secret_env_keys = ("ANTHROPIC_AUTH_TOKEN",)`
- `build_command`: usa `command_override` (se informado via `--agent-command` / `discover_command`) ou `DEFAULT_AGENT_COMMAND` / `DISCOVER_AGENT_COMMAND` com `read_only_tool_flags` / `write_tool_flags` / `model_flags` / `--resume`. Um prompt acima de `PROMPT_ARG_MAX_BYTES` (100.000 bytes) deixa `{prompt}` vazio e o executor o escreve no stdin do `claude -p` (com `AGENTIC_PROMPT` vazio).
- `create_parser`: retorna `AgentOutputParser(cwd)` (inalterado).
- `is_session_not_found`: verifica `"No conversation found"` em `stderr` ou `parser.error_text`.

#### `AgyAdapter` (`agy.py`)
- `id = "agy"`, `binary = "agy"`
- `allowed_env_keys = ()`, `secret_env_keys = ()`
- `build_command`:
  - Ignora `command_override` (FR-016: `--agent-command` aplica-se somente ao `claude`).
  - Valida `model` (recusa se começar com `"-"`, como `claude`).
  - Monta argumentos via `shlex.join(...)`:
    - Base: `["agy", "--output-format", "stream-json"]`
    - Se `model`: `["--model", model]`
    - Se `session_id`: `["--resume", session_id]`
    - Permissões (best-effort, nunca usando `--mode plan`):
      - **Read-only (`not can_write or force_read_only or discover`)**:
        - `["--sandbox", "--settings", json.dumps(read_only_settings)]`
        - `read_only_settings["permissions"]`:
          - `allow`: `["mcp(agentic-dev)", "read_file(*)"] + command_rules(policy.read_allow + RTK_ONLY_READ_COMMANDS)`
          - `deny`: `["write_file(*)"] + mcp_deny_rules(AGENTIC_MCP_DENIED + (DISCOVER_MCP_DENIED if discover else [])) + command_rules(policy.read_deny)`
      - **Write (`can_write and not force_read_only and not discover`)**:
        - `["--mode", "accept-edits", "--settings", json.dumps(write_settings)]`
        - `write_settings`: `toolPermission: "always-proceed"` + `permissions.allow: ["command(*)", "write_file(*)", "read_file(*)", "mcp(agentic-dev)"]` + `permissions.deny: mcp_deny_rules(AGENTIC_MCP_DENIED) + command_rules(policy.write_deny)`
    - Prompt por último, ligado ao `-p`: `["-p", prompt]`. Um prompt acima de `PROMPT_ARG_MAX_BYTES` (100.000 bytes) levanta `ValueError` antes do exec: o `agy` não lê o prompt do stdin.
- `create_parser`: retorna `AgyOutputParser(cwd, model=model)` mapeando:
  - `event == "init"` → `session_id = conversation_id`
  - `event == "step_update"` (`step_type == "agent_response"`) → streaming de `text_delta`, acúmulo de `RunStep` e uso parcial por `step_index`
  - `event == "step_update"` (`step_type == "tool"`, `state == "ACTIVE"`) → log `⚙ {tool_name}\n` e resumo `{name, target}` via `step_summary.summarize_target()`
  - `event == "result"` → `has_result = True`, `_result = response`, `is_error = status != "SUCCESS"`, `_final_usage` completo no formato `RunUsage` (`cost_usd = None`, `duration_ms = int(round(duration_seconds * 1000))`, `models = [{"model": model or "agy", ...}]`).
- `is_session_not_found`: retorna `True` quando:
  - `requested_session_id` está definido **e**
  - (`re.search(r'conversation\s+"[^"]+"\s+not found', stderr, re.IGNORECASE)` **ou** `(parser is not None and parser.session_id is not None and parser.session_id != requested_session_id)`).
  - Verificado no `Executor` **tanto em caso de erro quanto em caso de saída com código 0** (porque `agy` abre nova conversa com exit 0 quando o UUID não existe).

### 3.4 Falha de Executável Ausente em Tempo de Execução
- Se o binário de um adaptador foi removido do `PATH` após o registro e antes do job executar (`not adapter.is_available()`), o `Executor` lança `AgentFailed(f"Harness '{adapter.id}' não encontrado nesta máquina (executável '{adapter.binary}' ausente no PATH)")` antes de abrir o subprocesso.
