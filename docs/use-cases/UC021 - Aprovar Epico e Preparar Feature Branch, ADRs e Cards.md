# UC021 - Aprovar Épico e Preparar Feature Branch, ADRs e Cards

## 1. Visão Geral
- **ID:** UC021
- **Domínio:** Ciclo de Vida de Épicos
- **Objetivo:** Aprovar o épico técnico após validação de todas as decisões, escolher o quadro Kanban de destino e preparar, um repositório por vez, somente os repositórios afetados pelas decisões: em cada um, a feature branch `epic/<id8>-<slug>` criada da branch base do vínculo, os arquivos de ADR no `adr_dir` do vínculo e um PR em rascunho; depois, gerar automaticamente os cards no Backlog via agente de geração de cards.
- **Superfícies de Acesso:** Interface Web (`ApprovalBar` → `ApproveDialog`, aba **Tarefas** → `TasksTab`), API REST (`POST /api/v1/projects/{project_id}/epics/{epic_id}/approve`, `POST .../prepare/retry`, `POST .../cards/generate`), MCP (`approve_epic`, `retry_epic_preparation`, `generate_epic_cards_for_changes`), WebSocket (`/ws/runners`, `/ws/clients`).

## 2. Atores e Permissões
- **Ator Principal:** Usuário autenticado (membro ou administrador).
- **Atores Secundários:** Local Runner do usuário aprovador (`EPIC_DISPATCH`), Agente do pipeline **Geração de cards** (preset `Gerador de cards`), GitHub CLI (`gh`) no runner, Serviço `structured_output`.
- **Pré-condições de Permissão:** Exige acesso ao repositório (`require_dispatch_access`) e token `write` via PAT/MCP; os jobs de preparação rodam exclusivamente nos runners de quem aprovou (ou repetiu/gerou mudanças).

## 3. Pré-condições
- Épico ativo em `status = "planning"`, sem `product_in_review`, sem rodada técnica aberta e com pelo menos uma decisão ativa, todas aprovadas (`review_state = "approved"`).
- `revision` informada coincide com `epic.technical_revision`.
- Ao menos uma decisão ativa cita um repositório ativo do projeto (versão atual com `repository_ids` não vazio).
- Para geração de cards: pipeline `card_generation` possui agente compatível (`can_write = false`, auto-semeado com `"Gerador de cards"` se vazio).

## 4. Pós-condições
- **Em caso de sucesso (1ª aprovação):**
  - `approved_at`, `approved_by_id`, `approved_revision`, `target_board_id` e `requested_by_id` gravados.
  - Cada repositório afetado (união dos repositórios das versões atuais das decisões ativas) ganha uma linha em `epic_repositories` com `prepare_status = "pending"` e `prepare_action = "prepare"`; os demais vínculos do projeto não são tocados.
  - Em cada repositório afetado, na ordem do vínculo, o runner cria a feature branch `epic/<id8>-<slug>` (o mesmo nome em todos) a partir do `default_branch` do vínculo, grava `<adr_dir>/<id8>-<key>-<slug>.md` para as decisões que citam o repositório e para as decisões do projeto (sem repositório), faz push e abre o PR de feature em rascunho (`draft`) daquele repositório. A linha passa a `done` com `feature_pr_url`, `feature_pr_state = "open"` e `prepared_revision`.
  - Agente `card_generation` lê PRD, repositórios afetados e decisões no workspace de planejamento `<data_dir>/workspaces/<project_id>/epics/<epic_id>/` (com cada repositório afetado destacado em `origin/<feature_branch>`, somente leitura, sem executar `worktree_setup_command` e com `workspace_guard` protegendo a pasta comum e as worktrees filhas) e devolve envelope `cards` com `cards[].repository` (com recuperação `Instructor`/`LiteLLM` se necessário). Projetos com um único repositório afetado mantêm o caminho compatível com runners v14/v15; com mais de um repositório afetado, o despacho exige máquina v16 com todos os clones afetados (`backend/app/services/orchestrator.py`, `runner/agentic_runner/executor.py`).
  - Cards criados atomicamente no Backlog do `target_board_id` com `type = "task"`, `repository_id` resolvido do envelope, `requirement_refs`, `decision_keys` válidas e `requested_by_id = epic.requested_by_id`, disparando `trigger_column` se Backlog tiver agentes.
  - Épico passa para `status = "executing"` e `cards_generated_revision = approved_revision`.
- **Em caso de sucesso (reaprovação após revisão):**
  - Repositório afetado que já tem a branch recebe `update_adrs` (ADRs atualizadas sem commit quando nada mudou); repositório novo no conjunto recebe `prepare`; repositório que saiu do conjunto mantém linha, branch e PR intocados.
  - Sem repositório novo, o épico volta a `executing` mantendo os cards atuais e o usuário pode acionar **Gerar cards para as mudanças** (`scope = "changed"`); com repositório novo, a geração `scope = "changed"` é disparada em seguida.
- **Em caso de falha:**
  - O repositório em preparação fica `failed` com `prepare_error` e `failures` incrementado; o épico entra em `status = "prepare_failed"` com `prepare_error = "Falha ao preparar <rótulo>: <motivo>"`, preservando a ação pendente para **Tentar de novo**; os repositórios seguintes não são tentados e os concluídos são preservados.

## 5. Fluxo Principal
1. Com todas as decisões em **Aprovado**, o usuário clica em **Aprovar épico** na `ApprovalBar`.
2. O modal `ApproveDialog` mostra a prévia de `EpicRead.repositories` (cada repositório com branch nova ou atualização de ADRs, branch base e `adr_dir`), as **Decisões do projeto** (sem repositório, com ADR em cada repositório preparado) e os quadros Kanban do projeto (pré-selecionando `epic.target_board_id` ou o quadro padrão); o usuário confirma.
3. O frontend envia `POST /api/v1/projects/{project_id}/epics/{epic_id}/approve` com `{revision, board_id}`.
4. O backend valida pré-condições, calcula os repositórios afetados, cria/atualiza as linhas de `epic_repositories`, grava aprovação, muda status para `preparing` e enfileira o job do primeiro repositório pendente (`job_action = "prepare"` ou `"update_adrs"`, `job_repository_id`), ocupando uma única vaga em `max_parallel` e aguardando na fila do projeto se necessário.
5. Quando há runner com o clone **daquele** repositório e vaga livre, o backend envia `EPIC_DISPATCH` com `repository_id`, `repository_label`, `base_branch`, `adr_dir`, `setup_command`, `adrs` e `pr` do repositório; a linha passa a `running` e `attempts` é incrementado. O runner cria a worktree do épico no repositório, executa `worktree_setup_command` (se configurado), cria a branch, grava as ADRs, comita, faz push, cria o PR draft via `gh` e devolve `EPIC_FINISHED` (transmitindo `EPIC_LOG` ao vivo).
6. Ao receber `EPIC_FINISHED` com sucesso, o backend marca o repositório `done`, registra `feature_branch` no épico e o PR na linha, e despacha o próximo repositório pendente herdando a vaga (`inherit_slot`).
7. Concluídos todos os repositórios, na primeira aprovação o backend muda `job_action` para `generate_cards` (`scope = "all"`), monta `context.repositories` (rótulo, slug, pasta e `feature_branch` apenas dos repositórios afetados), `context.decisions[].repositories` e, em `scope = "changed"`, `context.existing_cards[].repository`, e despacha em `EPIC_DISPATCH.repositories` cada afetado com `base_branch = feature_branch` (levando `StepSpec.effort` e gravando `effort` em `AgentRun.agent_snapshot`; se o runner for `< v12` e houver `effort`, registra `RunWarning` `effort_ignored` e transmite aviso via `EPIC_LOG`). Com mais de um repositório afetado, exige máquina v16 com todos os clones afetados; com um único afetado, mantém `repository_id`/`base_branch` legados para runners v14/v15.
8. Ao receber `EPIC_FINISHED` de `generate_cards`, o backend parseia (ou normaliza via `Instructor`/`LiteLLM`) o envelope de cards, resolve `cards[].repository` contra os repositórios afetados (precedência `alias` → `owner/repo` → pasta, sem diferenciar maiúsculas; implícito quando há um único afetado), aloca números no quadro alvo, cria os cards como `task` vinculados ao épico com `repository_id` no Backlog do `target_board_id`, atualiza `cards_generated_revision`, move o épico para `executing`, chama `trigger_column` para os cards criados e emite `EPIC_UPDATED` e `CARD_UPDATED`.

## 6. Fluxos Alternativos
- **FA01 - Tentar preparação novamente (`POST .../prepare/retry`):**
  1. Com o épico em `prepare_failed`, a aba **Tarefas** mostra as etapas por repositório, o erro nomeando o repositório e o botão **Tentar de novo**.
  2. A retentativa recomeça pelo primeiro repositório não concluído (os `failed`, depois os `pending`, na ordem), sem repetir os `done`; se todos estiverem concluídos, refaz a geração de cards.
- **FA02 - Reaprovação e geração incremental de cards (`POST .../cards/generate`):**
  1. Após nova rodada de revisão e reaprovação, os repositórios com branch rodam `update_adrs`; sem repositório novo, o épico volta a `executing` com `cards_generated_revision < approved_revision`.
  2. Na aba **Tarefas**, aparece o botão **Gerar cards para as mudanças**, disparando `generate_cards` com `scope = "changed"` e lista de `existing_cards` (filtrando `type != "epic"`) para evitar duplicação.
- **FA03 - Falta de clone ou vaga no runner durante preparação:**
  1. Os jobs `prepare`, `update_adrs` e `generate_cards` participam da fila global de vagas do projeto (`waiting_slot` / `queued`) e da detecção automática de clone ausente (`waiting_clone`, abrindo o modal de confirmação de clone `UC032`); a preparação de um repositório espera só o clone dele.

## 7. Fluxos de Exceção e Erros
| Código / Status | Condição | Comportamento Esperado |
|---|---|---|
| `404 board_not_found` | Quadro destino não pertence ao projeto ou não existe | Recusa aprovação. |
| `409 epic_state` | Épico não está em `planning`, sem decisões, ou há decisão em `Revisar` | Recusa aprovação explicando o impedimento. |
| `409 round_open` / `409 product_in_review` | Rodada técnica aberta ou produto em revisão | Bloqueia aprovação até fechamento/confirmação. |
| `409 technical_changed` | `revision` desatualizada | Solicita recarregar antes de aprovar. |
| `409 no_affected_repositories` | Nenhuma decisão ativa cita um repositório ativo do projeto (`backend/app/services/epics.py:174`, `backend/tests/test_epic_repositories.py::test_approval_without_affected_repositories_is_refused`) | Recusa aprovação pedindo para revisar as decisões; o épico continua em `planning`. |
| `prepare_failed` (assíncrono) | Card sem `repository` em épico com mais de um repositório afetado, ou referência desconhecida/fora do conjunto afetado (`backend/app/services/epic_execution.py`, `backend/tests/test_epic_repositories.py::test_multi_repo_generation_rejects_missing_or_unaffected_repository_and_retries`) | Falha atomicamente sem criar cards (`Card cita repositório fora do épico: <ref>` ou `Card sem repositório definido (<title>): informe repository entre <rótulos>`), deixa o épico em `prepare_failed` e **Tentar de novo** refaz a geração. |
| `prepare_failed` (assíncrono) | Falha no `git`/`gh`, comando de setup, agente gerador sem saída recuperável, harness ausente ou clone recusado (`backend/app/services/epic_execution.py:488`) | Marca o repositório `failed`, grava `prepare_error` nomeando-o e aguarda **Tentar de novo**. |

## 8. Regras de Negócio
- **RN01:** As ADRs são gravadas deterministicamente pelo runner com o conteúdo das versões aprovadas das decisões em `<adr_dir>/<id8>-<key>-<slug>.md` do vínculo; cada repositório recebe as decisões que o citam e as decisões do projeto (`backend/app/services/epic_execution.py:112`).
- **RN02:** Todos os cards gerados na preparação ou geração por mudanças nascem com `type = "task"` (`Tarefa`), herdando `requested_by_id` do usuário que aprovou/disparou e rastreando `requirement_refs` e `decision_keys` válidas.
- **RN03:** Chaves de decisão desconhecidas retornadas pelo gerador são descartadas com aviso em log para manter consistência referencial.
- **RN04:** Decisão do projeto (sem repositório) não seleciona repositório; o conjunto afetado é a união dos repositórios ativos citados pelas versões atuais das decisões ativas (`backend/app/services/epic_repositories.py:126`).
- **RN05:** Os repositórios são preparados em sequência, na ordem dos vínculos, com um único job por épico (`epics.job_repository_id`); falha interrompe a sequência e a retentativa recomeça pelo primeiro não concluído; só entram os repositórios do conjunto afetado atual, então um repositório que saiu do conjunto numa revisão após a falha não é preparado nem tocado (`backend/app/services/epic_execution.py:310`, `backend/app/services/epic_execution.py:349`, `backend/app/services/epic_repositories.py:135`, `backend/tests/test_epic_repositories.py::test_a_failure_names_the_repository_and_retry_resumes_from_it`, `backend/tests/test_epic_repositories.py::test_reapproval_after_a_failure_leaves_the_failed_repository_that_left`).
- **RN07:** A geração de cards vê e atribui cards exclusivamente aos repositórios afetados do épico; a resolução de `cards[].repository` reaproveita `project_repositories.resolve_repository_ref` (mesma regra das decisões técnicas) e falha atomicamente quando um card cita repositório fora do conjunto ou omite `repository` com mais de um afetado (`backend/app/services/project_repositories.py`, `backend/app/services/epic_execution.py`, `backend/tests/test_epic_repositories.py::test_generated_cards_resolve_alias_slug_and_folder_into_the_target_board_backlog`).
- **RN06:** O PR de feature de cada repositório tem o título do épico e corpo com objetivo, **Decisões técnicas** do repositório, **Decisões do projeto** e `Closes #N` só das issues dos cards daquele repositório (`backend/app/services/epic_execution.py:158`).

## 9. Contratos e Referências Técnicas
- **Endpoints / Tools / Comandos / Mensagens WS:** `POST /api/v1/projects/{project_id}/epics/{epic_id}/approve`, `POST .../prepare/retry`, `POST .../cards/generate`, MCP `approve_epic`, `retry_epic_preparation`, `generate_epic_cards_for_changes`, WS `EPIC_DISPATCH` (`repository_id`, `repository_label`, `adr_dir`), `EPIC_FINISHED`, `EPIC_LOG`, `EPIC_UPDATED`, `SLOT_QUEUE`.
- **Modelos / Tabelas Principais:** `epics` (`job_repository_id`), `epic_repositories`, `tech_decisions`, `tech_decision_versions`, `task_cards`, `agent_runs`, `usage_records`.
- **Arquivos de Referência no Código:** `backend/app/api/v1/epics.py`, `backend/app/services/epics.py`, `backend/app/services/epic_repositories.py`, `backend/app/services/epic_execution.py`, `backend/app/services/orchestrator.py`, `backend/app/models/epic_repository.py`, `backend/alembic/versions/0052_epic_repositories.py`, `backend/tests/test_epic_repositories.py`, `runner/agentic_runner/executor.py`, `frontend/src/components/epic/ApprovalBar.tsx`, `frontend/src/components/epic/ApproveDialog.tsx`, `frontend/src/components/epic/TasksTab.tsx`.
- **Specs e ADRs Relacionados:** `specs/029-epics-replace-deliveries/spec.md`, `specs/029-epics-replace-deliveries/adr-0019-epics-replace-deliveries.md`, `specs/030-default-epic-agents/spec.md`, `docs/adr/0e59abf6-D1-modelo-de-dados-e-migracao-do-tipo-do-ca.md`, `docs/adr/f075e931-D7-esforco-no-contrato-de-despacho-e-protoc.md`, `docs/adr/f075e931-D10-aviso-de-esforco-ignorado-gerado-pela-pl.md`, `docs/adr/fefb9785-D1-criacao-atomica-do-card-epico-com-board.md`, `docs/adr/fefb9785-D7-exclusao-do-card-epico-de-metricas-progr.md`, `docs/adr/1e9a218d-D11-estado-do-epico-por-repositorio-e-revisa.md`, `docs/adr/1e9a218d-D12-preparacao-sequencial-encadeada-por-repo.md`, `docs/adr/1e9a218d-D13-branch-de-feature-adrs-e-pr-por-reposito.md`, `docs/adr/1e9a218d-D21-diagnosticos-com-codigos-de-erro-e-repos.md`.
