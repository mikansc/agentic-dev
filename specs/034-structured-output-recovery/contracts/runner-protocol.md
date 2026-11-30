# Runner Protocol Contract: Retomada de Handoff e Compatibilidade `v9`

Protocolo WebSocket: **`PROTOCOL_VERSION = 9`** (inalterado, sem desconexão `4426`).

---

## 1. Template de Comando do Agente no `runner`

`DEFAULT_AGENT_COMMAND` em `runner/agentic_runner/executor.py`:

```text
claude -p --output-format stream-json --verbose {model_flags} {tool_flags} {session_flags} -- {prompt}
```

- Na execução normal (1ª tentativa do passo): `{session_flags}` é string vazia `""`.
- Em templates customizados (`--agent-command`) que **não** contenham `{session_flags}`: `render_command` continua funcionando sem erro quando `session_id` é `None`, e marca a sessão como não retomável para o passo.
- Em passos com `step["command"]` explícito: `--resume` nunca é tentado.

---

## 2. Fluxo de `Handoff` no Último Passo (`produce_handoff = true`)

Quando `is_last_step(job, step)` e `job.get("produce_handoff")` são verdadeiros:

1. **Extração direta**: executa `extract_handoff(parser.output)` (`runner/agentic_runner/handoff.py`, stdlib apenas).
   - Se válido: retorna `{"handoff": extracted}` em `AGENT_RUN_FINISHED` (`status="success"`), comportamento idêntico ao atual.
2. **Elegibilidade para `--resume` (`FR-001`)**: se `extract_handoff` levantar `HandoffError(reason)`:
   - Elegível somente se `parser.session_id` estiver presente, `not step.get("command")` e `"{session_flags}" in self.agent_command`.
3. **Execução única de `--resume` somente leitura (`FR-002`, `FR-003`)**:
   - Toma snapshot do diretório via `workspace_guard.snapshot(cwd)` antes de iniciar e executa `workspace_guard.restore(cwd, snap)` no `finally` (mesmo quando `step.get("can_write")` é `True`).
   - Renderiza comando com `tool_flags = read_only_tool_flags(self.policy)` e `session_flags = shlex.join(["--resume", parser.session_id])`.
   - Prompt de retomada:
     ```text
     Your previous reply had an invalid <handoff> block: <reason>.
     Do not edit any files or run write commands. Reply ONLY with the corrected <handoff>{...}</handoff> block:

     <HANDOFF_INSTRUCTION>
     ```
   - Transmite logs pelo `LOG_STREAM` (`system`: aviso de retry de handoff) e soma tokens/custos/steps com `merge_usage(parser.usage, retry_parser.usage)`.
   - Se a 2ª resposta contiver `<handoff>` válido:
     - `output` reportado preserva o texto original: `f"{parser.output}\n\n<handoff>{json.dumps(extracted, ensure_ascii=False)}</handoff>"` (com `redact` de segredo aplicado).
     - Adiciona warning `{"code": "handoff_retried", "detail": str(first_exc)}`.
     - Emite `AGENT_RUN_FINISHED(status="success", handoff=extracted, ...)`.
4. **Encaminhamento ao `backend` quando persistir inválido (`FR-004`, `SC-003`)**:
   - Se o passo não era elegível para `--resume`, se `SessionNotFound` ocorrer na retomada ou se a 2ª tentativa também levantar `HandoffError(last_reason)`:
     - **Não** levanta `AgentFailed` no `runner`.
     - Mantém o `output` original da 1ª execução, o consumo acumulado (`merge_usage` quando houve tentativa) e adiciona warning `{"code": "handoff_unparsed", "detail": str(last_reason)}`.
     - Emite `AGENT_RUN_FINISHED(status="success", handoff=None, output=..., warnings=[..., {"code": "handoff_unparsed", ...}])`.
     - `run_card_job` prossegue até `commit_hash = await git.head_commit(path)` e emite `JOB_FINISHED(status="success", commit_hash=..., pr_url=...)`, delegando ao `backend` tentar o `Instructor` e, caso irrecuperável, marcar `last_run` e `card` como `failed` preservando `commit_hash` e `pr_url`.

---

## 3. Matriz de Compatibilidade durante Deploy Gradual (`v9`)

| `runner` | `backend` | Comportamento |
|---|---|---|
| Novo (`v9`) | Novo (`v9`) | Cadeia completa: `--resume` read-only → preservação de `commit_hash` → fallback `Instructor` no `backend`. |
| Antigo (`v9`) | Novo (`v9`) | Conexão mantida; Discover/Técnico/Cards já usam `Instructor`; Handoff segue validação estrita do runner antigo até atualizar o pacote `agentic-runner`. |
| Novo (`v9`) | Antigo (`v9`) | Conexão mantida; `--resume` já recupera handoffs no runner; se falhar e vier `handoff=None`, o `backend` antigo já barra o avanço e marca o card como `failed` (`HANDOFF_MISSING`). |
