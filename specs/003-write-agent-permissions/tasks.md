---

description: "Task list for 003-write-agent-permissions"
---

# Tasks: Agentes com Escrita Conseguem Gravar no Repositório

**Input**: Design documents from `/specs/003-write-agent-permissions/`

**Prerequisites**: [plan.md](plan.md), [spec.md](spec.md), [research.md](research.md), [data-model.md](data-model.md), [contracts/](contracts/), [quickstart.md](quickstart.md)

**Tests**: Incluídos. A constituição (princípio V) exige testes para os contratos WebSocket, e o [quickstart.md](quickstart.md) lista a cobertura mínima.

**Organization**: As tarefas estão agrupadas por história de usuário, para que cada história possa ser implementada e testada de forma independente.

## Format: `[ID] [P?] [Story] Description`

- **[P]**: pode rodar em paralelo (arquivos diferentes, sem dependência de tarefas incompletas)
- **[Story]**: história de usuário da tarefa (US1–US4, ver [spec.md](spec.md))

## Path Conventions

Três projetos na raiz do repositório: `runner/`, `backend/` e `frontend/`. Os comandos de teste estão em [quickstart.md](quickstart.md#testes-automatizados).

---

## Phase 1: Setup

**Purpose**: Confirmar que o Claude Code instalado se comporta como o [research.md](research.md) descreve, antes de mexer no código.

- [X] T001 Rodar a seção "Verificação do CLI" de `specs/003-write-agent-permissions/quickstart.md` num diretório temporário e confirmar o resultado esperado: `notes/a.txt` e `other/` criados, commit `test` presente, e `permission_denials` com só o `git push` e o Write em `/tmp/outside.txt`. Se o resultado divergir, parar e atualizar `research.md` R2–R5 antes de seguir.

---

## Phase 2: Foundational (Blocking Prerequisites)

**Purpose**: Fazer a resposta do agente sobreviver a uma falha do passo. O FR-007 depende disso: em falha, `output` e `skills_called` hoje vão vazios.

**⚠️ CRITICAL**: US1 e US2 dependem desta fase.

- [X] T002 Escrever um teste que falha em `runner/tests/test_executor.py`: um agente com comando `cat <events.jsonl>`, cujo evento `result` tem `"subtype": "error_during_execution", "is_error": true, "result": "partial answer"`, gera um `AGENT_RUN_FINISHED` com `status == "failed"`, `output == "partial answer"` e `skills_called` preenchido a partir de um `tool_use` de `Skill`. Seguir o padrão de `test_stream_json_answer_and_skills_are_collected`.
- [X] T003 Em `runner/agentic_runner/executor.py`, fazer `AgentFailed` carregar o `AgentOutputParser` (atributo opcional `parser`). `_run_agent` passa o parser nos dois `raise` (código de saída diferente de 0 e `is_error`). No `except Exception` de `_run_step`, se a exceção for `AgentFailed` com parser, preencher `output` e `skills_called` do `result` antes de `status="failed"`. O T002 deve passar, e os testes existentes também.

**Checkpoint**: Um passo que falha depois de rodar o agente envia a resposta ao backend, que já grava `output` em qualquer status.

---

## Phase 3: User Story 1 - Agente com escrita grava arquivos de fato (Priority: P1) 🎯 MVP

**Goal**: Agentes com `can_write` usando o comando padrão recebem `--setting-sources project,local --permission-mode acceptEdits --allowedTools <ALLOW> --disallowedTools <DENY>` (FR-001 a FR-004).

**Independent Test**: Cenário manual 1 de [quickstart.md](quickstart.md): um agente com escrita cria `specs/999-demo/spec.md` e faz commit, sem nenhuma aprovação manual.

### Tests for User Story 1

- [X] T004 [US1] Em `runner/tests/test_executor.py`, trocar a asserção de `can_write: True` em `test_read_only_agents_get_edit_tools_disabled` (hoje `"claude  p"`) por um teste novo, `test_writable_agents_get_accept_edits_and_command_allowlist`. Usar `shlex.split` no comando gerado por `render_command("claude {tool_flags} -- {prompt}", {"name": "a", "can_write": True}, "p")` e verificar:
  - a sequência `--setting-sources project,local --permission-mode acceptEdits`;
  - depois de `--allowedTools`, cada regra como um argumento próprio, incluindo `Bash(git commit)`, `Bash(git commit *)`, `Bash(mkdir *)`, `Bash(ls)` e `Bash(npm *)`;
  - depois de `--disallowedTools`, `Bash(git push *)` e as quatro regras `* publish *` de [contracts/runner-command.md](contracts/runner-command.md);
  - nenhuma regra ALLOW igual a `Bash(git push *)`, `Bash(git *)` ou `Bash(curl *)`;
  - os dois últimos argumentos são `--` e `p`.
- [X] T005 [US1] Em `runner/tests/test_executor.py`, estender `test_default_command_keeps_prompt_out_of_variadic_tool_flags` para `can_write: True`: o comando gerado a partir de `DEFAULT_AGENT_COMMAND` termina com `-- p`, e um prompt que começa com `--` (ex.: `"--help me"`) continua como um único argumento depois do `--` em `shlex.split`.

### Implementation for User Story 1

- [X] T006 [US1] Em `runner/agentic_runner/executor.py`:
  - criar `WRITE_ALLOWED_COMMANDS: tuple[str, ...]` com os prefixos da tabela ALLOW de [contracts/runner-command.md](contracts/runner-command.md) (`ls`, `pwd`, `mkdir`; `git status`, `git diff`, `git log`, `git show`, `git add`, `git commit`, `git rm`, `git mv`, `git restore`; `uv`, `npm`, `pnpm`, `yarn`; `pytest`, `ruff`, `mypy`, `npx vitest`, `npx tsc`, `npx eslint`);
  - criar `WRITE_DENIED_RULES: tuple[str, ...]` com `Bash(git push *)`, `Bash(npm publish *)`, `Bash(pnpm publish *)`, `Bash(yarn publish *)` e `Bash(uv publish *)`;
  - montar `WRITE_TOOL_FLAGS` com `shlex.join(["--setting-sources", "project,local", "--permission-mode", "acceptEdits", "--allowedTools", *rules, "--disallowedTools", *WRITE_DENIED_RULES])`, onde `rules` traz `Bash(p)` e `Bash(p *)` para cada prefixo;
  - acima das constantes, um comentário curto no estilo do arquivo, citando que `--setting-sources` existe porque hooks de usuário reescrevem comandos (research R4).
- [X] T007 [US1] Em `runner/agentic_runner/executor.py`, `render_command` passa a usar `tool_flags=WRITE_TOOL_FLAGS if step.get("can_write") else READ_ONLY_TOOL_FLAGS`. Atualizar o docstring do módulo (parágrafo "Agents without `can_write`…") para dizer também o que os agentes com escrita recebem. T004 e T005 devem passar.

**Checkpoint**: Com o runner novo e um `claude` real, o cenário manual 1 do quickstart passa. A US1 está entregue: agentes com escrita gravam.

---

## Phase 4: User Story 2 - Negação de permissão fica visível (Priority: P1)

**Goal**: Ler `result.permission_denials`. Em qualquer agente, registrar o aviso `permission_denied`. Em agente com escrita, falhar o passo (FR-006 a FR-009).

**Independent Test**: Cenário manual 2 de [quickstart.md](quickstart.md): pedir `git push` a um agente com escrita. A execução fica *Falhou*, com o aviso citando `Bash git push origin HEAD`, e a fase não avança.

### Tests for User Story 2

- [X] T008 [P] [US2] Em `runner/tests/test_agent_output.py`, adicionar estes testes:
  - um evento `result` com `permission_denials` de Write (`tool_input.file_path` absoluto dentro do repositório), Bash (`tool_input.command`) e NotebookEdit (`notebook_path`) preenche `parser.permission_denials`, na ordem;
  - `format_denials(denials, repo_path)` devolve `"Denied 3 action(s): Write specs/x/spec.md; Bash git push origin main; NotebookEdit nb.ipynb"`, com caminho relativo ao repositório;
  - um caminho fora do repositório fica absoluto;
  - um item sem `file_path`, `notebook_path` nem `command` mostra só o `tool_name`;
  - um alvo com mais de 200 caracteres é truncado em 200;
  - 25 negações geram 20 itens e o sufixo `; … (+5 more)`;
  - saída que não é stream-json e `result` sem o campo deixam `permission_denials == []`.
- [X] T009 [P] [US2] Em `runner/tests/test_executor.py`, adicionar testes com comando `cat <events.jsonl>`, cujo `result` é `success`, `is_error: false`, com uma negação Bash `git push origin main` e `result: "could not push"`:
  - com `can_write: True` e dois passos: o primeiro `AGENT_RUN_FINISHED` tem `status == "failed"`, `output == "could not push"`, `warnings == [{"code": "permission_denied", "detail": "Denied 1 action(s): Bash git push origin main"}]` e `error` igual a `"Agent '<name>' was denied 1 action(s); see the permission_denied warning"`. O segundo passo não roda, e `JOB_FINISHED.status == "failed"`;
  - com `can_write: False`, o passo fica `success`, com o mesmo aviso. Esse teste exige um repositório git, então usar a fixture `repo`;
  - sem `permission_denials`, a lista de avisos não muda (regressão).
- [X] T010 [P] [US2] Em `backend/tests/test_websocket_protocol.py`, seguir o padrão de `test_failed_step_skips_the_remaining_ones`: um `AGENT_RUN_FINISHED` com `status: "failed"`, `output` não vazio e o aviso `permission_denied` é gravado em `agent_runs`, com `output` e `warnings` intactos, e repassado ao browser. O passo seguinte fica `skipped`, e a fase não avança.
- [X] T011 [P] [US2] Em `frontend/src/components/runs/AgentRunList.test.tsx`, adicionar um caso: uma execução com `warnings: [{ code: 'permission_denied', detail: 'Denied 1 action(s): Bash git push origin main' }]` mostra o texto em português de `WARNING_TEXT.permission_denied` e o `detail`.

### Implementation for User Story 2

- [X] T012 [US2] Em `runner/agentic_runner/tools/agent_output.py`:
  - adicionar `self.permission_denials: list[dict[str, Any]] = []`, preenchido em `_handle` no ramo `result`, a partir de `event.get("permission_denials") or []`, aceitando só itens `dict`;
  - criar a função de módulo `format_denials(denials: list[dict[str, Any]], repo: Path) -> str`:
    - o alvo é `file_path`, depois `notebook_path`, depois `command`; se não houver nenhum, só o `tool_name`;
    - um caminho dentro de `repo` fica relativo (`Path.relative_to`, com fallback para o absoluto);
    - cada alvo é truncado em 200 caracteres;
    - no máximo 20 itens, juntados por `"; "`, mais `"; … (+N more)"`, com o prefixo `"Denied N action(s): "`;
  - atualizar o docstring do módulo.

  T008 deve passar.
- [X] T013 [US2] Em `runner/agentic_runner/executor.py`, `_run_step`, logo depois de `_run_agent` (e depois da restauração do guard, que está no `finally`):
  - se `parser.permission_denials` não estiver vazio, acrescentar `{"code": "permission_denied", "detail": format_denials(...)}` a `warnings` e logar `system` `"⛔ Agent '<name>' was denied N action(s)\n"`;
  - se `step.get("can_write")`, lançar `AgentFailed(...)` com o parser (T003) e a mensagem de [contracts/runner-command.md](contracts/runner-command.md).

  T009 deve passar.
- [X] T014 [P] [US2] Em `backend/app/schemas/agents.py`, acrescentar `"permission_denied"` ao `Literal` de `RunWarning.code`. Em `backend/app/models/agent.py`, atualizar o comentário de `warnings`, que hoje cita `"write_attempt" | "chain_input_truncated"`. T010 deve passar.
- [X] T015 [P] [US2] Em `frontend/src/types/api.ts`, acrescentar `'permission_denied'` ao tipo de `RunWarning.code`. Em `frontend/src/components/runs/AgentRunList.tsx`, acrescentar a `WARNING_TEXT`: `permission_denied: 'O agente teve ações negadas por falta de permissão.'`. T011 deve passar.

**Checkpoint**: Execuções com negação aparecem como falha (agentes com escrita) ou com aviso (agentes sem escrita) no app, e nenhuma avança em silêncio (SC-002).

---

## Phase 5: User Story 3 - Agentes sem escrita continuam protegidos (Priority: P1)

**Goal**: Garantir por teste que nada da US1 vaza para agentes sem escrita (FR-005).

**Independent Test**: Cenário manual 3 de [quickstart.md](quickstart.md): `git status --porcelain` vazio e aviso `write_attempt`.

- [ ] T016 [US3] Em `runner/tests/test_executor.py`, adicionar `test_read_only_agents_get_no_write_permissions`:
  - fixar o literal `READ_ONLY_TOOL_FLAGS == '--disallowedTools "Edit,Write,NotebookEdit"'`;
  - para `can_write: False` com `DEFAULT_AGENT_COMMAND`, verificar que o comando não contém `--permission-mode`, `--allowedTools` nem `--setting-sources`;
  - para `can_write` ausente do step, verificar o mesmo comportamento.
- [ ] T017 [US3] Rodar `cd runner && uv run pytest tests/test_workspace_guard.py tests/test_executor.py -k "read_only or reverted or writable_agent_keeps"` e confirmar que os testes do guard e de agentes sem escrita da 002 continuam passando sem alteração (SC-003). Se algum falhar, corrigir `runner/agentic_runner/executor.py` sem mudar os testes da 002.

**Checkpoint**: O comportamento dos agentes sem escrita está fixado por teste.

---

## Phase 6: User Story 4 - Comandos personalizados continuam funcionando (Priority: P2)

**Goal**: Comandos por agente e templates próprios continuam respeitados, e a ajuda explica as permissões (FR-010 a FR-012).

**Independent Test**: Cenário manual 4 de [quickstart.md](quickstart.md): um agente com escrita e comando `echo ok` executa exatamente `echo ok`.

- [ ] T018 [P] [US4] Em `runner/tests/test_executor.py`, estender `test_render_prefers_explicit_command`:
  - com `{"name": "a", "command": "make test", "can_write": True}`, o resultado é exatamente `"make test"`;
  - com o template `"mytool {prompt}"`, sem `{tool_flags}`, e `can_write: True`, o resultado é `"mytool p"`, sem flags.
- [ ] T019 [P] [US4] Em `runner/agentic_runner/cli.py`, atualizar o texto de ajuda de `--agent-command`. `{tool_flags}` bloqueia as ferramentas de edição para agentes sem escrita. Para agentes com escrita, aceita edições dentro do repositório, libera uma lista fixa de comandos, nega publicação (`git push`, `* publish`) e ignora as configurações de usuário do Claude Code. A ajuda aponta o README para a lista completa.
- [ ] T020 [P] [US4] Em `README.md`, no parágrafo do comando padrão (hoje "Por padrão cada agente é executado com…"), acrescentar o que cada tipo de agente recebe em `{tool_flags}`, a lista ALLOW/DENY de [contracts/runner-command.md](contracts/runner-command.md) e dois avisos:
  - uma ação negada faz um agente com escrita falhar;
  - quem depende de hooks ou permissões pessoais deve usar `--agent-command` sem `{tool_flags}`.

**Checkpoint**: Todas as histórias estão entregues.

---

## Phase 7: Polish & Cross-Cutting Concerns

- [ ] T021 [P] Em `specs/003-write-agent-permissions/adr-0002-write-agent-permissions.md`, mudar o status para `Accepted` com a data. Em `specs/002-agent-catalog/adr-0001-agent-catalog-readonly-runs.md`, acrescentar ao lado da frase "O `--permission-mode` não foi necessário" a nota "(corrigido pelo ADR-0002, feature 003)".
- [ ] T022 Rodar a suíte completa do [quickstart.md](quickstart.md#testes-automatizados): `cd runner && uv run pytest && uv run mypy agentic_runner`, `cd backend && uv run pytest && uv run mypy app` e `cd frontend && npm test && npm run typecheck`. Tudo precisa passar.
- [ ] T023 Rodar os cenários manuais 1 a 4 do [quickstart.md](quickstart.md) com um runner local apontando para `/tmp/sandbox-repo` e registrar o resultado no PR.
- [ ] T024 Depois do merge e da atualização do runner na máquina do desenvolvedor, executar de novo a fase Technical Decisions da delivery "Autenticação via GitHub" em produção e confirmar que a spec foi criada no repositório (SC-001, cenário manual 5).

---

## Dependencies & Execution Order

### Phase Dependencies

- **Setup (Phase 1)**: sem dependências. Bloqueia tudo se o CLI divergir do research.
- **Foundational (Phase 2)**: depende do Setup. Bloqueia a US2 (T013 usa o parser em `AgentFailed`).
- **US1 (Phase 3)**: depende só do Setup. Pode começar em paralelo com a Phase 2, mas ambas mexem em `executor.py`, então é melhor em sequência.
- **US2 (Phase 4)**: depende da Phase 2. As tarefas de backend e frontend (T010, T011, T014, T015) não dependem do runner e podem rodar a qualquer momento.
- **US3 (Phase 5)**: depende da US1, porque verifica que a US1 não vazou.
- **US4 (Phase 6)**: T018 depende da US1. T019 e T020 dependem só do contrato.
- **Polish (Phase 7)**: depende de todas as histórias.

### User Story Dependencies

```text
Setup ─┬─ Foundational ── US2 (runner: T012 → T013)
       └─ US1 ─┬─ US3
               └─ US4 (T018)
US2 backend/frontend (T010, T014, T011, T015): independentes
US4 docs (T019, T020): independentes
```

### Within Each User Story

- Os testes vêm antes e precisam falhar antes da implementação.
- `agent_output.py` (T012) vem antes de `executor.py` (T013).
- As tarefas de `executor.py` e `test_executor.py` (T002–T007, T009, T013, T016, T018) mexem nos mesmos arquivos e não podem rodar em paralelo entre si.

### Parallel Opportunities

- T008, T010 e T011 (testes de três projetos diferentes) em paralelo.
- T014 (backend) e T015 (frontend) em paralelo, entre si e com o trabalho do runner.
- T019 (`cli.py`), T020 (`README.md`) e T021 (ADRs) em paralelo.

---

## Parallel Example: User Story 2

```bash
# Testes em três projetos ao mesmo tempo:
Task: "T008 parser permission_denials em runner/tests/test_agent_output.py"
Task: "T010 AGENT_RUN_FINISHED failed com permission_denied em backend/tests/test_websocket_protocol.py"
Task: "T011 texto do aviso em frontend/src/components/runs/AgentRunList.test.tsx"

# Implementação fora do runner ao mesmo tempo:
Task: "T014 RunWarning.code em backend/app/schemas/agents.py"
Task: "T015 WARNING_TEXT em frontend/src/components/runs/AgentRunList.tsx"
```

---

## Implementation Strategy

### MVP First (User Story 1 Only)

1. Phase 1: verificar o CLI (T001).
2. Phase 3: US1 (T004–T007).
3. **Parar e validar**: cenário manual 1. Já resolve o defeito de produção: agentes com escrita gravam.

O MVP pode ir para produção sozinho. O risco é que negações continuem silenciosas até a US2.

### Incremental Delivery

1. Setup + US1 → agentes com escrita gravam (MVP).
2. Foundational + US2 → negações visíveis e falha do passo.
3. US3 → regressão dos agentes sem escrita fixada por teste.
4. US4 → ajuda e README atualizados.
5. Polish → ADRs, suíte completa, validação manual e reexecução em produção.

Recomendado: entregar Setup a US4 em um único PR. A US1 sem a US2 deixa negações silenciosas, e a US2 sem a US1 faria todo agente com escrita falhar.

---

## Notes

- [P] = arquivos diferentes, sem dependência de tarefa incompleta.
- Não alterar os testes da 002, exceto a asserção `"claude  p"` em `test_read_only_agents_get_edit_tools_disabled`, que é o comportamento defeituoso (T004).
- Não há migração de banco nem nova versão de protocolo ([research.md](research.md) R7).
- Commitar ao fim de cada fase.
