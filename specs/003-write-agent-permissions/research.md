# Research: Agentes com Escrita Conseguem Gravar no Repositório

**Feature**: [spec.md](spec.md) | **Plan**: [plan.md](plan.md) | **Date**: 2026-10-24

Ponto de partida (código atual):

- `DEFAULT_AGENT_COMMAND = "claude -p --output-format stream-json --verbose {tool_flags} -- {prompt}"` (`runner/agentic_runner/executor.py`).
- `{tool_flags}` vale `--disallowedTools "Edit,Write,NotebookEdit"` para agentes sem escrita e `""` para agentes com escrita.
- O `AgentOutputParser` lê o evento `result` (resposta e `is_error`) e ignora o resto.
- Um passo falha só por código de saída diferente de 0 ou por `is_error`. Quando falha, o `AGENT_RUN_FINISHED` vai com `output = ""`.

Todos os experimentos abaixo usaram o Claude Code 2.1.308, o modelo haiku e um repositório git vazio no scratchpad.

---

## R1. Por que a escrita é negada hoje

**Decision**: A causa é a ausência de modo de permissão no `claude -p`. Não é falta de ferramentas.

**Evidence**: Com o comando de hoje para agentes com escrita (sem `{tool_flags}`), pedi um `Write notes/a.txt` e um `mkdir -p other && git push`. O resultado foi `subtype: "success"`, `is_error: false`, nenhum arquivo criado e `permission_denials` com as duas ações. É o mesmo padrão da execução de produção de 2026-10-24 22:38.

**Rationale**: Em modo `-p` não há ninguém para responder um pedido de permissão. O que precisaria de aprovação é negado, e o agente segue em frente e termina "com sucesso".

---

## R2. Como liberar edição de arquivos (FR-001, FR-004)

**Decision**: Agentes com escrita rodam com `--permission-mode acceptEdits`.

**Evidence**: Com `acceptEdits`:
- `Write notes/a.txt` e `mkdir -p other` dentro do repositório passaram;
- `Write /tmp/outside-probe-xyz.txt`, fora do repositório, foi negado e apareceu em `permission_denials`.

**Rationale**: O `acceptEdits` aprova sozinho as edições dentro do diretório de trabalho e mantém negadas as que ficam fora. Isso atende o FR-001 e o FR-004 sem nenhum código de verificação de caminho no runner.

**Alternatives considered**:
- *`bypassPermissions` / `--dangerously-skip-permissions`*: libera qualquer comando, até fora do repositório. Contraria a resposta Q1 (lista fixa) e o FR-004. Rejeitada.
- *`--permission-mode auto`*: o resultado depende de um classificador, e não de uma lista conhecida, então não dá para documentar nem testar de forma determinística (FR-003b, SC-005). Rejeitada.
- *`--permission-prompt-tool` com um servidor MCP no runner aprovando por regra*: dá controle total, mas exige um servidor MCP dentro do runner, o que é desproporcional para uma lista fixa. Fica como evolução se a Q1 virar "configurável por agente".

---

## R3. Como liberar só a lista fixa de comandos (FR-002, FR-003, FR-003a)

**Decision**: Junto com o `acceptEdits`, passar:
- `--allowedTools` com regras `Bash(<prefixo> *)` para a lista segura;
- `--disallowedTools` com os comandos que publicam algo para fora da máquina.

As regras de negação têm precedência sobre as de permissão. Assim, `Bash(git push *)` continua negado mesmo que algum dia a lista ganhe um `git *` genérico. A lista exata está em [contracts/runner-command.md](contracts/runner-command.md).

**Evidence**: Com `--setting-sources project,local` (ver R4):
- `ls notes`, `git add notes` e `git commit -m test` passaram, e o commit apareceu no log;
- `git push origin main` (regra de negação) e `curl -s https://example.com` (fora da lista) foram negados.

**Rationale**: É a forma nativa do CLI de expressar uma lista fixa. A lista fica em um único lugar do runner e é documentada na ajuda (FR-003b, FR-012).

**Limitação aceita**: gerenciadores de pacote e executores de teste rodam scripts do próprio projeto (`npm run x`, `uv run x`). A lista limita *quais programas* o agente chama, mas não o que os scripts do projeto fazem. Isso é coerente com o modelo de confiança: o projeto é do próprio desenvolvedor. Entra no ADR.

**Alternatives considered**:
- *`Bash(git *)` com negação de `push`*: libera também `git reset --hard`, `git clean`, `git checkout` de outra branch e `git remote`. Rejeitada; a lista nomeia os subcomandos locais necessários.
- *Liberar `cat`, `find`, `grep` via Bash*: o agente já tem as ferramentas Read, Glob e Grep, e o `find -delete`/`-exec` escaparia da regra. Ficam de fora; só `ls` e `pwd` entram.

---

## R4. Hooks e configurações do usuário interferem nas regras

**Decision**: Agentes com escrita rodam com `--setting-sources project,local`, que ignora as configurações de usuário (`~/.claude/settings.json`).

**Evidence**: Sem essa flag, na máquina do desenvolvedor, o hook RTK das configurações de usuário reescreveu `ls notes` para `rtk ls notes` e `git commit` para `rtk git commit`. As regras `Bash(ls *)` e `Bash(git commit *)` deixaram de bater, e os comandos foram negados. Com a flag, as mesmas regras funcionaram.

**Rationale**: O que um agente com escrita pode fazer precisa ser previsível e igual em qualquer máquina (SC-005). As configurações do projeto (`.claude/settings.json`, `.claude/skills/`) e as locais continuam valendo, e é nelas que o projeto declara skills e hooks próprios.

**Risco**: hooks, plugins e permissões pessoais do desenvolvedor deixam de valer para agentes com escrita. Quem quiser o comportamento antigo usa um modelo de comando próprio sem `{tool_flags}` (FR-011). Isso fica documentado na ajuda.

**Alternatives considered**:
- *Acrescentar variantes `Bash(rtk git commit *)` na lista*: resolve só um hook específico de uma máquina. Rejeitada.
- *Aplicar `--setting-sources` também a agentes sem escrita*: muda o comportamento deles, o que o FR-005 proíbe. Rejeitada nesta feature.

---

## R5. Como detectar as ações negadas (FR-006)

**Decision**: Ler `permission_denials` do evento `result` do stream-json no `AgentOutputParser`. Cada item tem `tool_name`, `tool_use_id` e `tool_input`.

**Evidence**: O campo apareceu nos três experimentos, com `tool_input.file_path` para Write e `tool_input.command` para Bash.

**Formato do aviso**:
- `{"code": "permission_denied", "detail": "Denied 2 action(s): Write specs/x/spec.md; Bash git push origin main"}`.
- O alvo é `file_path` (relativo ao repositório quando estiver dentro dele), `notebook_path` ou `command`. Sem nenhum desses, é o nome da ferramenta sozinho.
- Cada alvo é truncado em 200 caracteres. Entram até 20 itens; acima disso, o texto termina com `; … (+N more)`.

**Rationale**: O dado já vem estruturado do CLI. Comandos personalizados e saídas que não são stream-json não trazem o campo, e então nenhum aviso é gerado, como previsto no edge case da spec.

**Alternatives considered**: procurar frases como "permission denied" no texto da resposta. É frágil e depende do idioma. Rejeitada.

---

## R6. Falha do passo com escrita e preservação da resposta (FR-007, FR-008)

**Decision**:
- Depois do agente terminar, se houver negações, o aviso `permission_denied` é acrescentado em qualquer caso.
- Se o passo tem `can_write`, ele falha com o erro `Agent '<name>' was denied <N> action(s); see the permission_denied warning`.
- Em toda falha em que o agente chegou a rodar (negação, `is_error` ou código de saída diferente de 0), o `AGENT_RUN_FINISHED` leva o `output` e as `skills_called` que o parser coletou. Hoje esses campos vão vazios.

**Rationale**: Uma falha já interrompe os passos seguintes e o job, e o backend já não avança card nem fase em falha (comportamento da 002). Isso cumpre o FR-007 sem mexer no orquestrador. Hoje a falha descarta o parser; guardar a resposta atende "a resposta final continua no histórico".

---

## R7. Protocolo e backend

**Decision**: Sem nova versão de protocolo e sem migração.
- `RunWarning.code` já aceita qualquer string, e `agent_runs.warnings` é JSON.
- Só muda a documentação dos códigos conhecidos: `Literal[...]` no schema e no tipo do frontend, e o texto do aviso em `AgentRunList`.

**Rationale**: Runners antigos simplesmente não enviam o código novo, e o backend já grava `output` em falhas.

---

## R8. Comandos personalizados (FR-010, FR-011)

**Decision**: Sem mudança de lógica:
- `render_command` continua devolvendo `step["command"]` sem tocar nele;
- um template próprio só recebe flags se usar `{tool_flags}`.

O que muda é o *conteúdo* de `{tool_flags}` para agentes com escrita. Quem já usa um template próprio com `{tool_flags}` e uma ferramenta que não seja o Claude Code passa a receber flags que ela pode não conhecer. Isso já acontecia com os agentes sem escrita, e fica documentado.
