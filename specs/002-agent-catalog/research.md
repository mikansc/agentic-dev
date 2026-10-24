# Research: Catálogo de Agentes e Execuções Sem Escrita no Repositório

**Feature**: [spec.md](spec.md) | **Plan**: [plan.md](plan.md) | **Date**: 2026-10-23

Ponto de partida (código atual):

- `StageConfig.agents` / `ColumnConfig.agents` guardam `AgentSpec` inline em JSON (nome, modelo, prompt, skills, command).
- O runner (`runner/agentic_runner/executor.py`) roda `claude --print {prompt}` no repositório, sem restrição de escrita.
- Fases encadeiam sempre (o stdout do agente anterior entra no prompt do próximo). Colunas nunca encadeiam.
- Só existem logs brutos (`AgentRunLog`). A resposta de cada agente não fica registrada, exceto o stdout final de uma fase, que vira `DeliveryStageData.content`.

---

## R1. Como impedir que um agente grave no repositório

**Decision**: Usar duas camadas, executadas no runner:

1. **Prevenção**: quando o agente tem `can_write = false` e usa o comando padrão (Claude Code CLI), o runner adiciona `--disallowedTools "Edit,Write,NotebookEdit"` (placeholder `{tool_flags}` do template). Agentes com `command` personalizado não recebem flags, e a proteção deles vem só da camada 2.
2. **Detecção e restauração** (`WorkspaceGuard`, em `runner/agentic_runner/tools/workspace_guard.py`). Antes do agente rodar, o guard tira um snapshot do repositório:
   - `HEAD` atual;
   - o índice, como uma árvore gravada com `git write-tree`;
   - para cada caminho em `git status --porcelain=v1 -z --untracked-files=all`, o blob do conteúdo atual (`git hash-object -w`), ou a marca "ausente".

   Depois da execução, o guard tira um snapshot novo e compara os dois:
   - se o `HEAD` mudou (o agente commitou ou trocou de branch), volta com `git checkout -q <branch original>` e `git reset -q --soft <HEAD original>`;
   - caminho que estava limpo antes e mudou volta com `git restore --source=HEAD --staged --worktree`;
   - caminho que estava sujo antes volta ao blob salvo, com `git cat-file blob`;
   - arquivo novo que não existia antes é apagado;
   - por fim, o índice volta com `git read-tree <árvore salva>`.

   Os caminhos restaurados vão como `warnings: ["write_attempt", ...]` no resultado da execução (FR-013).

**Rationale**: A prevenção cobre o caso comum, o Claude Code com suas ferramentas de edição. A restauração cobre o resto: Bash, comandos personalizados, scripts que geram arquivos. Ela também preserva as alterações não commitadas que o desenvolvedor já tinha, porque o guard só desfaz o que mudou durante a execução. Os blobs ficam no banco de objetos do git (`.git/objects`), que não é a árvore de trabalho, e o `git gc` limpa depois. Sem repositório git, o guard não consegue restaurar. Nesse caso, o runner recusa rodar agente sem permissão de escrita e falha com mensagem clara.

**Alternatives considered**:
- *Rodar em `git worktree` temporário*: isola totalmente, mas o agente não veria as alterações não commitadas, nem as que um agente com escrita anterior do mesmo pipeline acabou de fazer. Também custa um checkout por passo. Rejeitada.
- *Bind mount / sandbox somente leitura* (sandbox-exec, bubblewrap, containers): depende do sistema operacional e seria mais uma dependência no runner, que precisa rodar em macOS, Linux e Windows. Fica como evolução futura.
- *Só `--disallowedTools`*: não cobre Bash (`echo > file`) nem comandos personalizados, e assim não atende o SC-001. Rejeitada como camada única.

**Limitação aceita**: caminhos ignorados pelo `.gitignore` (por exemplo `node_modules/`, `dist/`) ficam fora do snapshot. Varrer esses diretórios a cada passo é caro, e eles não são conteúdo versionado. Essa limitação entra no ADR e nas Assumptions da spec.

---

## R2. Concorrência entre jobs e o guard

**Decision**: Todo job, de card ou de fase, passa a usar o `_repo_lock` já existente no `Executor`. Hoje só os jobs de card usam. Dentro de um job, o guard funciona por passo: snapshot antes do agente e restauração depois.

**Rationale**: Se um job de fase restaurasse arquivos enquanto um job de card escreve na mesma árvore, ele apagaria alterações legítimas. Serializar é o mais simples e casa com o modelo atual de uma árvore de trabalho por runner.

**Alternatives considered**: um lock só para agentes sem escrita. Rejeitada, porque um agente com escrita rodando em paralelo também quebraria a comparação do snapshot.

---

## R3. Coletar a resposta final e as skills chamadas

**Decision**: O comando padrão passa a ser `claude -p --output-format stream-json --verbose {tool_flags} {prompt}`. O runner lê o NDJSON linha a linha:
- eventos `assistant` com texto vão para `LOG_STREAM` (stdout), como hoje;
- blocos `tool_use` com `name == "Skill"` registram `input.skill` (ou `input.command`) em `skills_called` e também viram linha de log;
- o evento final `{"type": "result"}` traz `result`, que é a resposta final, e `is_error`.

Com `command` personalizado ou um template que não produz stream-json, a resposta é o stdout inteiro e `skills_called` fica vazio. O runner detecta isso quando a primeira linha não é JSON válido com `type`.

**Rationale**: Hoje a "resposta" de uma fase é o stdout bruto, que mistura raciocínio e resposta. O evento `result` dá exatamente a resposta final, e os `tool_use` dão as skills chamadas (FR-014) sem pedir nada ao agente.

**Alternatives considered**: pedir ao agente que escreva a resposta num arquivo. Contradiz a feature. Rejeitada.

---

## R4. Onde mora a definição do agente e como o runner a recebe

**Decision**: Nova tabela `agents`, com escopo de projeto. O backend resolve cada passo do pipeline na hora do dispatch e manda ao runner um snapshot completo do agente: `agent_id`, `version`, nome, modelo, prompt, skills, command e `can_write`, mais o `chain_previous` do passo. O runner continua sem banco e sem chamadas REST.

**Rationale**: A edição de um agente vale para as próximas execuções (FR-005). Uma execução em andamento usa a versão do momento do dispatch (edge case "agente editado durante execução"). O `version` vai em `agent_runs.agent_snapshot` para rastreabilidade.

**Alternatives considered**: o runner buscar o agente por ID via REST. Isso criaria um canal novo cloud ← runner fora do WebSocket e adicionaria latência. Rejeitada.

---

## R5. Modelo dos passos de pipeline

**Decision**: Nova tabela `pipeline_steps (project_id, scope, target, position, agent_id, chain_previous)`:
- `scope` é `phase` ou `column`, e `target` é o valor do enum;
- `agent_id` é FK com `ondelete=RESTRICT`.

`column_configs` mantém só o `auto_advance` e perde a coluna `agents`. A tabela `stage_configs` é removida, porque sem `agents` fica vazia. A leitura e a escrita do pipeline passam a usar `pipeline_steps`.

**Rationale**: A FK com `RESTRICT` garante, no banco, o FR-004 (não excluir agente em uso) e o FR-010 (não salvar passo com agente inexistente). Com isso, "onde este agente é usado?" vira uma consulta simples. Uma lista de IDs em JSON não teria nenhuma dessas garantias.

**Alternatives considered**: guardar `[{agent_id, chain_previous}]` no JSON atual. É mais barato de migrar, mas a integridade ficaria só na aplicação, e a consulta de uso exigiria varrer JSON. Rejeitada.

---

## R6. Semântica do encadeamento

**Decision**:
- `chain_previous` é booleano por passo, e o primeiro passo é sempre `false` (o backend rejeita com 422 caso contrário).
- O passo encadeado recebe a seção `## Output of the previous agent` com a **resposta final** (R3) do passo imediatamente anterior, truncada em `MAX_CHAIN_CHARS = 100_000`. Quando trunca, o runner registra o warning `chain_input_truncated`.
- O contexto da tarefa ou da entrega continua indo para todos os passos.
- A resposta do último passo de um pipeline de fase continua sendo o artefato da fase (FR-018). Essa regra independe de `chain_previous`.

**Rationale**: Segue as Assumptions da spec e mantém o comportamento atual quando a migração liga o encadeamento nas fases.

---

## R7. Registro das execuções

**Decision**: Nova tabela `agent_runs`, com uma linha por passo executado. O runner emite dois eventos novos por passo, `AGENT_RUN_STARTED` e `AGENT_RUN_FINISHED`. O backend persiste o resultado e repassa ao navegador como `AGENT_RUN_UPDATED`, na mesma iteração do event loop em que recebe o evento, o que atende o SC-006 (≤ 2 s). `JOB_FINISHED` e `STAGE_FINISHED` continuam existindo e fecham o job.

**Rationale**: É o único jeito de mostrar resposta, skills, status e avisos por agente (US3 cenário 3). `AgentRunLog` continua guardando o streaming bruto.

---

## R8. Compatibilidade de protocolo runner ↔ cloud

**Decision**: `RUNNER_REGISTER` ganha o campo `protocol_version: int` (padrão 1 quando ausente), e o backend exige `>= 2`. Runner antigo recebe `ERROR "Runner outdated: upgrade agentic-runner"` e a conexão fecha. Os dispatches trocam `agents` por `steps`.

**Rationale**: Um runner antigo que recebesse `steps` quebraria com `KeyError` e, pior, rodaria sem o guard de escrita. Recusar explicitamente é mais seguro.

---

## R9. Migração de dados (0002)

**Decision**: Migração Alembic `0002_agent_catalog`, em Python puro com `sa.table`, sem SQL específico de dialeto, para rodar em SQLite (testes) e em PostgreSQL:

1. Cria `agents`, `pipeline_steps` e `agent_runs`.
2. Para cada projeto, lê `stage_configs.agents` e `column_configs.agents`. Deduplica pela tupla `(name, model, prompt, skills ordenadas, command)`. Quando o nome colide com conteúdo diferente, usa `"<name> (2)"`, `"(3)"` etc.
3. Marca `can_write = true` em todo agente que aparece em alguma coluna (FR-020).
4. Cria os passos na mesma ordem, com `chain_previous = (scope == 'phase' and position > 0)`.
5. Remove `column_configs.agents` e a tabela `stage_configs`.

O `downgrade` reconstrói o JSON inline a partir de `pipeline_steps` + `agents`.

**Rationale**: Atende a US5 e o SC-005 sem nenhuma ação manual. O `test_migration_matches_models` já exercita upgrade, check e downgrade.

---

## R10. UI

**Decision**:
- Nova aba **Agentes** em `AppShell`, entre "Pipelines" e "Runner".
  - `AgentCatalog` mostra uma lista com nome, modelo, skills e um selo "pode gravar".
  - `AgentForm` é um modal com os campos de `AgentEditor` mais descrição e o toggle `can_write`. O `command` fica numa seção "Avançado" recolhida.
- `PipelineSettings` passa a usar um novo `StepEditor` no lugar de `AgentEditor`. Cada passo tem um select de agentes, um toggle "usar resposta do passo anterior" (oculto no primeiro passo) e um selo de escrita. Quando o projeto não tem agentes, a tela mostra um estado vazio com atalho para a aba Agentes.
- O detalhe do card e o `StageEditor` ganham `AgentRunList`, que mostra resposta, skills, status e avisos de cada passo.

**Rationale**: Reaproveita os padrões atuais (Styled Components, `@dnd-kit/sortable`, TanStack Query, `Modal`). Seguir o padrão de abas evita adicionar um router.
