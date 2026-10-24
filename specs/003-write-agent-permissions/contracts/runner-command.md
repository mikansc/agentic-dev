# Contract: Comando do agente no runner

Muda o valor de `{tool_flags}` para agentes com escrita. O resto do contrato da 002 continua igual: placeholders `{prompt}`, `{model}` e `{name}`, `--agent-command` / `AGENTIC_AGENT_COMMAND`, e o comando personalizado por agente.

## Template padrão (sem mudança)

```text
claude -p --output-format stream-json --verbose {tool_flags} -- {prompt}
```

O `--` continua obrigatório, porque `--allowedTools` e `--disallowedTools` são variádicos e engoliriam o prompt.

## `{tool_flags}` por tipo de agente

| Agente | `{tool_flags}` |
|--------|----------------|
| Sem escrita (`can_write = false`) | `--disallowedTools "Edit,Write,NotebookEdit"`, **sem mudança** (FR-005) |
| Com escrita (`can_write = true`) | `--setting-sources project,local --permission-mode acceptEdits --allowedTools <ALLOW…> --disallowedTools <DENY…>` |
| Comando personalizado no agente | não se aplica: o comando roda como cadastrado (FR-010) |

Cada regra vai como um argumento próprio, com escape de shell (`shlex.quote`).

### ALLOW: comandos liberados para agentes com escrita (FR-002, FR-003)

Cada prefixo entra como duas regras: `Bash(<prefixo>)` para o comando sem argumentos e `Bash(<prefixo> *)` para o comando com argumentos.

| Grupo | Prefixos |
|-------|----------|
| Leitura e diretórios | `ls`, `pwd`, `mkdir` |
| Git local | `git status`, `git diff`, `git log`, `git show`, `git add`, `git commit`, `git rm`, `git mv`, `git restore` |
| Gerenciadores de pacote | `uv`, `npm`, `pnpm`, `yarn` |
| Testes e lint | `pytest`, `ruff`, `mypy`, `npx vitest`, `npx tsc`, `npx eslint` |

As edições de arquivo (Write, Edit, NotebookEdit) dentro do repositório são liberadas pelo `acceptEdits`, não pela lista.

### DENY: sempre negados, mesmo que um prefixo da ALLOW os cubra (FR-003a)

`Bash(git push *)`, `Bash(npm publish *)`, `Bash(pnpm publish *)`, `Bash(yarn publish *)`, `Bash(uv publish *)`

## Tratamento do resultado (FR-006 a FR-008)

| Situação | Aviso | Status do passo |
|----------|-------|-----------------|
| `result.permission_denials` vazio ou ausente | nenhum | regra atual |
| Negações, agente com escrita | `permission_denied` | `failed`, com erro `Agent '<name>' was denied <N> action(s); see the permission_denied warning` |
| Negações, agente sem escrita | `permission_denied` | regra atual (sem mudança) |
| Saída que não é stream-json (comando personalizado) | nenhum | regra atual |

Em todo passo `failed` em que o agente chegou a rodar, o runner envia o `output` e as `skills_called` coletados.

## Ajuda do runner (FR-012)

A descrição de `--agent-command` em `agentic-runner start --help` diz que:
- para agentes sem escrita, `{tool_flags}` bloqueia as ferramentas de edição;
- para agentes com escrita, `{tool_flags}` aceita edições dentro do repositório, libera a lista fixa de comandos, nega a publicação e ignora as configurações de usuário do Claude Code.

A lista completa fica no README.
