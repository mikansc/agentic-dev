# UC034 - Executar Jobs em Worktrees Isoladas com Política de Comandos e Multi-Harness

## 1. Visão Geral
- **ID:** UC034
- **Domínio:** Local Runner, Clones e Execução Isolada
- **Objetivo:** Executar jobs de cards, épicos e turnos de Discover no Local Runner em git worktrees isoladas do clone original do usuário, roteando por capacidade de harness (`claude`, `agy` ou comando customizado), aplicando política rigorosa de comandos e proteção `WorkspaceGuard` para agentes somente leitura e limpando worktrees ao fim do ciclo.
- **Superfícies de Acesso:** Local Runner (`Executor`, `job_worktrees.py`, `discover_worktree.py`, `harnesses/`, `command_policy.py`, `workspace_guard.py`), WebSocket (`/ws/runners`: `JOB_DISPATCH`, `EPIC_DISPATCH`, `DISCOVER_DISPATCH`, `WORKTREE_SYNC`, `WORKTREE_RELEASE`).

## 2. Atores e Permissões
- **Ator Principal:** Local Runner (em nome do usuário que disparou o trabalho).
- **Atores Secundários:** CLI dos harnesses (`claude`, `agy`), Git, GitHub CLI (`gh`), Orquestrador Backend.
- **Pré-condições de Permissão:**
  - Agentes são somente leitura por padrão (`can_write = false`): ferramentas de edição (`Edit`, `Write`, `NotebookEdit`) bloqueadas, política de leitura aplicada em `command_policy.py` e `WorkspaceGuard` revertendo qualquer alteração residual na worktree ao final do passo.
  - Agentes com escrita (`can_write = true`) liberam edições dentro da worktree e comandos shell (exceto lista `write.deny` de `permissions.toml`), falhando o passo caso ocorra negação de permissão.

## 3. Pré-condições
- Runner online conectado ao `/ws/runners` pertencente ao usuário solicitante (`requested_by_id`), com o clone válido em `<raiz>/<repo>` e os harnesses necessários detectados no `PATH` (ignorando passos com `command` próprio).
- Vaga disponível em `max_parallel` (para jobs de card e ações `prepare`/`update_adrs`/`generate_cards` de épico).

## 4. Pós-condições
- **Em caso de sucesso:**
  - Worktree criada/reaproveitada: `<data-dir>/worktrees/<repository_id>/cards/<card_id>` (na branch `feature/<id8>-<slug>` a partir da `feature_branch` do épico ou `default_branch`), `<data-dir>/worktrees/<repository_id>/epics/<epic_id>` (na `feature_branch` do épico) ou, para turnos de Discover e Refinamento Técnico, o workspace multi-repositório `<data-dir>/workspaces/<project_id>/discover/` (pasta comum sem git com uma worktree destacada por repositório ativo em `<folder>/`, via `PlanningWorkspace`; a worktree legada `<data-dir>/worktrees/<id>/discover` é removida na primeira montagem). O mesmo construtor já prepara o layout `<data-dir>/workspaces/<project_id>/epics/<epic_id>/`, ainda não ligado à geração de cards. Travas de operação git são compartilhadas pelo caminho resolvido do clone físico entre `repository_id` distintos que apontem para o mesmo repositório.
  - Se o clone de origem estiver limpo no mesmo branch da worktree, o runner o desanexa (`detached HEAD`) e avisa no log; se estiver sujo nesse branch, o job falha sem corromper o trabalho local.
  - Ao final do passo, `output`, `skills_called`, `warnings`, `usage`, `handoff` (se produtor), `commit_hash` e `pr_url` retornam em `AGENT_RUN_FINISHED` / `JOB_FINISHED` / `EPIC_FINISHED` / `DISCOVER_FINISHED`, seguidos por `REPO_STATS` atualizado.
  - Quando cards ou épicos encerram o ciclo (arquivamento, conclusão pelo card controlador em `production` ou exclusão), `WORKTREE_RELEASE` (e `WORKTREE_SYNC` na conexão) removem suas worktrees do disco.
- **Em caso de falha:**
  - `WorkspaceGuard` restaura estado pré-passo em agentes somente leitura; credenciais temporárias (`agent_env`) nunca são persistidas em snapshot ou gravadas em logs (`redact_secrets`).

## 5. Fluxo Principal
1. Ao despachar um job, o backend identifica os `required_harnesses` dos passos sem comando customizado, valida disponibilidade nos runners online do usuário (falhando imediatamente com mensagem acionável se nenhum runner tiver o harness), verifica clone e adquire vaga.
2. O backend resolve em memória eventuais variáveis de provedor (`attach_agent_env` → `ANTHROPIC_BASE_URL` / `ANTHROPIC_AUTH_TOKEN` para modelos `claude` com perfil) e envia `JOB_DISPATCH`, `EPIC_DISPATCH` ou `DISCOVER_DISPATCH` com cada `StepSpec` (incluindo `effort` opcional no protocolo v12; se o runner for `< v12` e houver `effort`, o backend anota aviso `effort_ignored` sem bloquear o job).
3. No runner, o `Executor` adquire vaga no `SlotLimiter` (quando aplicável), valida o clone em `<raiz>/<repo>` (enviando `CLONE_MISSING` se inválido) e prepara a git worktree isolada correspondente (desanexando o clone origem se limpo no mesmo branch).
4. Se a worktree for recém-criada ou `worktree_setup_command` tiver mudado desde a última execução, o runner executa o comando de setup dentro da worktree (timeout 30 min, com `AGENTIC_WORKTREE` e `AGENTIC_ORIGIN_REPO`); em caso de erro, o job falha antes de rodar agentes.
5. Para jobs de card, executa ações embutidas (`ensure_pull_request` na `review`, `merge_pull_request` na `production` para épicos).
6. Para cada passo, seleciona o adaptador (`ClaudeAdapter`, `AgyAdapter` ou `command` customizado), valida eventuais `model` e `effort` contra `CLI_EFFORT_LEVELS` (recusando valores iniciados por `-` ou não suportados), injeta contexto de épico/handoff/`previous_output` (truncado em 100k chars se necessário com warning `chain_input_truncated`), expõe `AGENTIC_AGENT_EFFORT` (junto de `AGENTIC_AGENT_NAME` e `AGENTIC_AGENT_MODEL`), tira snapshot do `WorkspaceGuard` (se `!can_write`) e inicia o subprocesso (`--effort <nível>` logo após `--model <id>` nos adaptadores `claude` e `agy`) com streaming de `LOG_STREAM` em tempo real.
7. O runner traduz a `CommandPolicy` (padrões + `<data-dir>/permissions.toml` / `AGENTIC_RUNNER_PERMISSIONS`) para as flags nativas do harness (`claude` usa `--allowedTools`/`--disallowedTools` e `--setting-sources project,local` em escrita; `agy` usa `--sandbox` ou `--mode accept-edits`).
8. Ao término do passo, coleta métricas de uso (`RunUsage` com `steps`), restaura eventuais mutações via `WorkspaceGuard` (emitindo warning `write_attempt` se houver), extrai `<handoff>` se necessário e envia `AGENT_RUN_FINISHED` e `JOB_FINISHED`.

## 6. Fluxos Alternativos
- **FA01 - Template personalizado `AGENTIC_AGENT_COMMAND` / `--agent-command`:**
  1. Aplica-se exclusivamente a passos do harness `claude` sem `command` próprio no agente, substituindo `{prompt}`, `{model}`, `{name}`, `{model_flags}` (que inclui `--model` e `--effort`), `{tool_flags}` e `{session_flags}`, além de expor `AGENTIC_AGENT_EFFORT` no ambiente.
- **FA02 - Comando fixo no agente (`agent.command`, ex.: `make test`):**
  1. Executa diretamente o comando informado sem exigir binário de harness nem adicionar flags de permissão (recebendo `AGENTIC_AGENT_EFFORT` no ambiente); toda a saída vira resposta do passo (sem dados estruturados de uso).
- **FA03 - Arquivo adicional de permissões (`permissions.toml`):**
  1. Aceita `[read_only] allow/deny` e `[write] deny`, somando prefixos (inclusive com prefixo `rtk`) às listas padrão; regras conflitantes ou arquivo malformado impedem a inicialização do runner (código 2).
- **FA04 - Modelo de fallback em cards do Kanban, geração de cards e Discover/refinamento técnico (protocolos v17 e v21, épicos f80aaa16 e 3d2a411e):**
  1. Em jobs de card (`_send_card_job`) e na geração de cards (`dispatch_epic_job` com `epic.job_action == "generate_cards"`, protocolo v17+), `StepSpec.fallback` carrega `model`, `title`, `harness`, `effort`, `profile_unavailable` e `agent_env` próprio (nunca persistido). `prepare`, `update_adrs` e cards do tipo épico (`type == "epic"`) nunca recebem `FallbackSpec`. Em `DISCOVER_DISPATCH` (Discover e refinamento técnico, protocolo v21), `step.fallback` é enviado e `agent_env` do fallback só vai para runners com `protocol_version >= 21` (`DISCOVER_FALLBACK_PROTOCOL_VERSION = 21`). `required_harnesses` considera apenas o harness principal, e um perfil do fallback que não descriptografa só marca `profile_unavailable` (`backend/app/services/provider_profiles.py:289`).
  2. No runner, se a tentativa principal falhar por motivo elegível (classificador conservador sobre erro, `stderr` e parser), `_run_step` (em cards e geração de cards) e `run_discover_job` (em Discover e refinamento técnico, sempre com `session_id = None` e `transcript` completo) executam **uma única** tentativa com o fallback na mesma vaga/job_id, sem timeout próprio. Agentes com escrita em cards mantêm a worktree e recebem a seção `FALLBACK_CONTINUATION_INSTRUCTION`; agentes somente leitura (inclusive geração de cards e Discover) têm as alterações da tentativa principal revertidas antes via `workspace_guard`.
  3. Em sucesso, veredito, handoff (retomando a sessão do fallback) e a cadeia seguem normalmente; `AGENT_RUN_FINISHED` e `DISCOVER_FINISHED` levam `fallback` e `primary_attempt`. Cancelamento durante o fallback encerra o passo como `cancelled`; **Tentar novamente** e a retomada automática recomeçam pelo modelo principal.
  4. Runners pré-v17 em cards/geração de cards (`supports_fallback` falso) e runners `v19`/`v20` em Discover/refinamento técnico (`supports_discover_fallback` falso, `backend/app/services/connection_manager.py`) rodam o fluxo normalmente; se o principal falhar por motivo elegível, o backend grava `fallback_info.status = "outdated_runner"` e compõe o erro com os dois motivos.

## 7. Fluxos de Exceção e Erros
| Código / Status | Condição | Comportamento Esperado |
|---|---|---|
| Card `failed` (backend) | Nenhum runner online do usuário possui o harness exigido (`claude`/`agy`) | Falha imediata listando os harnesses ausentes e orientando clicar em **Verificar agora**. |
| Step `failed` (runner) | Executável do harness ausente no `PATH` no momento da execução ou `effort` inválido/iniciado por `-` | Falha cedo sem iniciar processo (`"Harness '<id>' não encontrado..."` ou `ValueError` em `validate_effort`). |
| Step `failed` (`can_write=true`) | Comando negado pela política (`write.deny` ou permissão) durante passo de escrita | Emite warning `permission_denied` e falha o passo para não avançar trabalho incompleto. |
| Warning `permission_denied` (`can_write=false`) | Agente somente leitura tenta comando de `WRITE_ONLY_COMMANDS` | Emite aviso indicando `(exige agente com escrita)`. |
| `clone_missing` (runner) | Clone ausente, inválido ou com `origin` diferente na hora do job | Emite `CLONE_MISSING` e retorna item para `waiting_clone`. |
| Step `failed` com dois motivos (runner v17) | Principal falhou por motivo elegível e o fallback também falhou, não tinha o harness no `PATH` (`unavailable_harness`) ou tinha perfil indisponível (`profile_unavailable`) | `error` = `Modelo principal: <motivo>\nModelo de fallback (<modelo>): <motivo>`; passos seguintes não rodam (`runner/tests/test_fallback.py`). |
| Step `failed` com `outdated_runner` (backend) | Runner v14 a v16 e falha elegível do principal em passo com fallback | `fallback_info.status = "outdated_runner"` e erro composto pedindo a atualização do runner (`backend/tests/test_runner_harness_routing.py`). |

## 8. Regras de Negócio
- **RN01:** Nenhum job altera o branch ou arquivos do clone original em `<raiz>/<repo>`; todo trabalho roda em worktrees isoladas sob `<data-dir>/worktrees/<repository_id>/` (chaveada por `repository_id` no protocolo v16) ou, para planejamento (Discover/Refinamento Técnico), sob `<data-dir>/workspaces/<project_id>/discover/` (uma worktree destacada por repositório em `<folder>/`).
- **RN02:** Agentes sem escrita (`can_write = false`) são bloqueados em comandos com efeito externo (`git push`, `gh` mutável/`gh api`, `publish`, `find`, `sed`, `awk`, `rtk proxy`) e têm alterações locais revertidas pelo `WorkspaceGuard` (arquivos ignorados no `.gitignore` ficam fora do escopo). Em modo workspace (`snapshot_workspace`/`restore_workspace`), cada worktree filha é restaurada individualmente e entradas criadas pelo agente na pasta comum são removidas, preservando worktrees montadas em paralelo.
- **RN03:** Agentes com escrita (`can_write = true`) rodam no `claude` com `--setting-sources project,local`, ignorando configurações/hooks pessoais do usuário (`~/.claude`) para previsibilidade.
- **RN04:** Um turno ativo no workspace de planejamento bloqueia a exclusão (`CLONE_DELETE`) de cada clone de origem usado pelos seus repositórios; ao excluir um clone, `CloneDeleter` remove também suas worktrees em `<data-dir>/workspaces/<project_id>/discover/<folder>` e `epics/<epic_id>/<folder>` (sem checagem de pendências git nessas cópias somente leitura).

## 9. Contratos e Referências Técnicas
- **Endpoints / Tools / Comandos / Mensagens WS:** WS `JOB_DISPATCH`, `EPIC_DISPATCH`, `DISCOVER_DISPATCH`, `WORKTREE_SYNC`, `WORKTREE_RELEASE`, `AGENT_RUN_STARTED`, `AGENT_RUN_FINISHED`, `JOB_FINISHED`, `LOG_STREAM`, `CLONE_MISSING`.
- **Modelos / Tabelas Principais:** `agents`, `agent_runs`, `agent_run_logs`, `model_catalog`.
- **Arquivos de Referência no Código:** `runner/agentic_runner/executor.py`, `runner/agentic_runner/job_worktrees.py`, `runner/agentic_runner/discover_worktree.py`, `runner/agentic_runner/deleter.py`, `runner/agentic_runner/slots.py`, `runner/agentic_runner/tools/command_policy.py`, `runner/agentic_runner/tools/workspace_guard.py`, `runner/agentic_runner/harnesses/base.py`, `runner/agentic_runner/harnesses/claude.py`, `runner/agentic_runner/harnesses/agy.py`, `runner/agentic_runner/harnesses/registry.py`, `runner/agentic_runner/fallback.py`, `backend/app/core/harnesses.py`, `backend/app/services/fallback_errors.py`, `backend/app/services/connection_manager.py`.
- **Specs e ADRs Relacionados:** `specs/002-agent-catalog/adr-0001-agent-catalog-readonly-runs.md`, `specs/003-write-agent-permissions/adr-0002-write-agent-permissions.md`, `specs/028-runner-worktree-jobs/adr-0018-runner-job-worktrees.md`, `specs/032-runner-command-policy/adr-0020-runner-command-policy.md`, `specs/035-multi-cli-harnesses/adr-0022-multi-cli-harnesses.md`, `docs/adr/f075e931-D1-niveis-de-esforco-declarados-no-registry.md`, `docs/adr/f075e931-D7-esforco-no-contrato-de-despacho-e-protoc.md`, `docs/adr/f075e931-D10-aviso-de-esforco-ignorado-gerado-pela-pl.md`, `docs/adr/fefb9785-D6-remocao-de-ready-for-merge-e-polling-de.md`, `docs/adr/f80aaa16-D2-execucao-do-fallback-no-runner-e-protoco.md`, `docs/adr/f80aaa16-D4-continuidade-de-escrita-prompt-de-retoma.md`, `docs/adr/3d2a411e-D2-execucao-do-fallback-em-discover-e-refin.md`, `docs/adr/3d2a411e-D4-acionamento-de-fallback-na-geracao-de-ca.md`.
