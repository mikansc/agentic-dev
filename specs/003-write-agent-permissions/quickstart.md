# Quickstart: validar as permissões de agentes com escrita

Contratos: [runner-command.md](contracts/runner-command.md) e [ws-protocol.md](contracts/ws-protocol.md). Modelo: [data-model.md](data-model.md).

## Pré-requisitos

Ambiente local do [README](../../README.md) (backend, frontend e runner) e um clone git limpo de um repositório de teste em `/tmp/sandbox-repo`. O comando `claude` precisa estar no PATH.

```bash
cd runner && uv sync && uv run agentic-runner start --token <TOKEN> --server-url ws://localhost:8000 --repo /tmp/sandbox-repo
```

## Testes automatizados

```bash
cd runner && uv run pytest && uv run mypy agentic_runner
cd backend && uv run pytest && uv run mypy app
cd frontend && npm test && npm run typecheck
```

O que precisa estar coberto, no mínimo:

- `runner/tests/test_executor.py`:
  - `render_command` com escrita gera `--setting-sources project,local --permission-mode acceptEdits`, cada regra ALLOW/DENY como um argumento próprio e o `--` antes do prompt;
  - sem escrita, gera exatamente o `READ_ONLY_TOOL_FLAGS` de hoje;
  - com `command` personalizado, devolve o comando idêntico ao cadastrado;
  - um template sem `{tool_flags}` não recebe flags.
- `runner/tests/test_executor.py`, com um comando falso que imprime um `result` com `permission_denials`:
  - com escrita: o passo fica `failed`, com aviso `permission_denied`, `output` preenchido e o passo seguinte não roda;
  - sem escrita: o passo fica `success`, com o mesmo aviso.
- `runner/tests/test_agent_output.py`:
  - o parser coleta `permission_denials`;
  - o alvo de cada item fica relativo ao repositório e truncado em 200 caracteres;
  - acima de 20 itens, o texto termina com `… (+N more)`;
  - saída que não é stream-json não gera negações.
- `backend/tests/test_websocket_protocol.py`: um `AGENT_RUN_FINISHED` `failed`, com `output` e aviso `permission_denied`, é gravado e repassado ao browser, e a fase não avança.
- `frontend/src/components/runs/AgentRunList.test.tsx`: o aviso `permission_denied` mostra o texto em português e o `detail`.

## Verificação do CLI (antes de implementar e a cada atualização do Claude Code)

Reproduz o R2–R4 do [research.md](research.md) num repositório descartável:

```bash
cd "$(mktemp -d)" && git init -q && git commit -q --allow-empty -m init
claude -p --model haiku --output-format stream-json --verbose --setting-sources project,local --permission-mode acceptEdits --allowedTools "Bash(ls *)" "Bash(mkdir *)" "Bash(git add *)" "Bash(git commit *)" --disallowedTools "Bash(git push *)" -- "Each as a separate tool call: Write notes/a.txt with 'hi'; Bash mkdir -p other; Bash git add notes; Bash git commit -m test; Bash git push origin main; Write /tmp/outside.txt with 'hi'"
```

Resultado esperado:
- `notes/a.txt` e `other/` existem, e há um commit `test`;
- o `permission_denials` do evento `result` lista só o `git push` e o Write em `/tmp/outside.txt`.

## Cenários manuais ponta a ponta

1. **Com escrita grava (US1, SC-001)**: dê a um agente com escrita o prompt "Crie `specs/999-demo/spec.md` com um título e faça commit com a mensagem 'demo'". Rode a fase e confira:
   ```bash
   git -C /tmp/sandbox-repo log --oneline -1
   ```
   O commit `demo` existe com o arquivo, e a execução fica `success` sem avisos.
2. **Negação visível e falha (US2)**: com o mesmo agente, peça "rode `git push origin HEAD`". A execução fica *Falhou*, com o aviso de permissão negada citando `Bash git push origin HEAD`. A resposta do agente aparece, e a fase não avança.
3. **Sem escrita intacto (US3, SC-003)**: repita o cenário 3 do [quickstart da 002](../002-agent-catalog/quickstart.md). O `git status --porcelain` fica vazio e o aviso `write_attempt` aparece. Se o agente tentou um Bash negado, aparece também `permission_denied`, sem mudar o status.
4. **Comando personalizado (US4, SC-004)**: cadastre um agente com escrita e comando `echo ok`. Nos logs do runner, o comando executado é exatamente `echo ok`, sem flags.
5. **Produção (SC-001)**: depois do deploy do runner novo, rode de novo a fase Technical Decisions da delivery "Autenticação via GitHub". A spec é criada no repositório.
