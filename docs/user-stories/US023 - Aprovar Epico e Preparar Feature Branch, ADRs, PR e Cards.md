# US023 - Aprovar Épico e Preparar Feature Branch, ADRs, PR e Cards

## 1. Identificação e Enquadramento
- **ID:** US023
- **Épico / Domínio:** Ciclo de Vida de Épicos
- **Prioridade:** P1
- **Superfícies:** Interface Web (`ApprovalBar` → `ApproveDialog`, `TasksTab`), API REST (`POST /api/v1/projects/{project_id}/epics/{epic_id}/approve`, `POST .../prepare/retry`, `POST .../cards/generate`, `POST /api/v1/projects/{project_id}/epics/{epic_id}/repositories/{repository_id}/adr-comment/publish`), MCP (`approve_epic`, `retry_epic_preparation`, `generate_epic_cards_for_changes`; republicação manual **Publicar de novo** exclusiva da web/REST), WebSocket (`EPIC_DISPATCH`, `EPIC_FINISHED`, `EPIC_LOG`, `EPIC_UPDATED`, `CARD_UPDATED`, `SLOT_QUEUE`)
- **Casos de Uso Relacionados:** [UC021](../use-cases/UC021%20-%20Aprovar%20Epico%20e%20Preparar%20Feature%20Branch,%20ADRs%20e%20Cards.md)

## 2. História de Usuário
> **Como** membro aprovando o plano técnico de um épico,
> **Quero** revisar os repositórios afetados, escolher o quadro Kanban destino e aprovar o épico para que o sistema crie a feature branch, grave as ADRs aprovadas e abra o PR em rascunho em cada repositório afetado, e gere os cards executáveis no Backlog,
> **Para que** a arquitetura aprovada vire código versionado e tarefas rastreáveis prontas para execução sem trabalho manual de setup.

## 3. Contexto e Motivação
- Conectar a aprovação humana de arquitetura diretamente à criação determinística de `epic/<id8>-<slug>`, arquivos `.md` de ADRs em `adr_dir` e cards rastreáveis a `requirement_refs`/`decision_keys` fecha a lacuna entre especificação e execução (`specs/029`, `specs/030`, `docs/adr/0e59abf6-D1`).

## 4. Critérios de Aceitação (Dado / Quando / Então)
### CA01 - Aprovação com seleção de quadro Kanban e preparação no Runner
- **Dado** um épico ativo em `planning`, sem `product_in_review` nem rodada aberta, com todas as decisões ativas aprovadas e `revision` atualizada,
- **Quando** o usuário aciona **Aprovar épico**, revisa no `ApproveDialog` os repositórios a preparar (branch nova ou atualização de ADRs, `adr_count` e destino das ADRs conforme `write_adrs` — arquivos em `adr_dir` ou comentário único no PR) e as decisões do projeto, confirma ou ajusta o quadro destino (pré-selecionado em `epic.target_board_id` ou no quadro padrão) e confirma (`POST .../approve`),
- **Então** o épico congela `epics.write_adrs` na primeira aprovação, vai para `preparing` e, um repositório afetado por vez, os runners do aprovador criam a worktree do épico, a branch `epic/<id8>-<slug>` a partir da branch base do vínculo e abrem o PR draft daquele repositório via `gh`: quando `write_adrs = true`, gravam deterministicamente as ADRs do repositório e do projeto em `<adr_dir>/<id8>-<key>-<slug>.md` do vínculo; quando `write_adrs = false`, não gravam arquivos de ADR e publicam/atualizam um único comentário Markdown no PR de feature (protocolo 21), sem bloquear a preparação se o comentário falhar. Repositórios não citados pelas decisões não recebem branch nem PR. Ao fim, disparam `generate_cards` (`scope = "all"`, levando `StepSpec.effort` e registrando `effort` no `agent_snapshot` do `AgentRun`).

### CA02 - Geração automática de cards rastreáveis no Backlog
- **Dado** os repositórios afetados preparados e montados em `<data_dir>/workspaces/<project_id>/epics/<epic_id>/` (somente leitura, destacados em `origin/<feature_branch>`, sem comando de preparo e protegidos pelo `workspace_guard`), e a resposta do agente `card_generation` (recuperada via `Instructor`/`LiteLLM` se necessário),
- **Quando** o backend processa `EPIC_FINISHED` de `generate_cards`,
- **Então** resolve `cards[].repository` contra os repositórios afetados (`alias` → `owner/repo` → pasta, sem diferenciar maiúsculas; implícito quando há um único afetado), cria os cards atomicamente no Backlog do `target_board_id` com `type = "task"`, `repository_id`, `requested_by_id = epic.requested_by_id`, `requirement_refs` e `decision_keys` válidas, move o épico para `executing`, dispara `trigger_column` se Backlog tiver agentes e emite `EPIC_UPDATED` e `CARD_UPDATED`.

### CA03 - Recuperação de falha (`prepare_failed`) e geração incremental após revisão
- **Dado** falha no `prepare`/`update_adrs`/`generate_cards`, ou reaprovação após revisão de decisões (`cards_generated_revision < approved_revision`),
- **Quando** o usuário aciona **Tentar de novo** (`POST .../prepare/retry`) ou **Gerar cards para as mudanças** (`POST .../cards/generate`),
- **Então** a retentativa recomeça pelo primeiro repositório não concluído (falhos, depois pendentes), sem repetir os concluídos, e refaz a geração de cards se todos estiverem concluídos; ou novos cards são gerados com `scope = "changed"` considerando `existing_cards` (apenas cards filhos `type != "epic"`, excluindo o card controlador do épico) para evitar duplicatas.

### CA04 - Republicação do comentário de ADRs no modo desligado (**Publicar de novo**)
- **Dado** um épico com `write_adrs = false` em que a publicação do comentário único no PR falhou (`adr_comment_status = "failed"`, inclusive por Runner v19/v20),
- **Quando** o usuário aciona **Publicar de novo** na aba **Tarefas** (`POST .../repositories/{repository_id}/adr-comment/publish`, exclusivo da web/REST),
- **Então** o backend enfileira `comment_adrs` (`202 Accepted`) sem alterar `epic.status` nem `epic_repositories.prepare_status`, e atualiza apenas o estado do comentário no PR ao concluir (com orientação para atualizar o Runner caso só máquinas `< 21` estejam online).

## 5. Regras e Restrições de Negócio
- **RN01:** Quando `write_adrs = true`, as ADRs são escritas pelo Runner exatamente com o texto das versões aprovadas das decisões; quando `write_adrs = false`, o mesmo conteúdo vai para um único comentário Markdown idempotente no PR de feature via `gh` (Runner v21+). `epics.write_adrs` é congelado na primeira aprovação (`backend/alembic/versions/0064_optional_project_adrs.py`).
- **RN02:** Todos os cards gerados na preparação ou por mudanças nascem com `type = "task"` (`Tarefa`), descartando eventuais `decision_keys` inexistentes com log de aviso.
- **RN03:** `prepare`, `update_adrs` e `generate_cards` respeitam a fila de vagas `max_parallel` (um job por épico, herdando a vaga entre repositórios) e acionam `waiting_clone` (`US034`) caso falte o clone local do repositório em preparação.
- **RN04:** Decisão do projeto (sem repositório) não seleciona repositório; sua ADR vai para cada repositório preparado e aparece em **Decisões do projeto** no corpo dos PRs (`backend/tests/test_epic_repositories.py::test_each_affected_repository_gets_its_branch_adrs_and_pr_in_turn`).
- **RN05:** A reaprovação prepara repositório novo, atualiza as ADRs dos já preparados e deixa intocados os que saíram do conjunto (`backend/tests/test_epic_repositories.py::test_reapproval_prepares_the_new_repository_and_leaves_the_one_that_left`).

## 6. Cenários de Borda e Segurança
- **CB01 - Decisão em `Revisar`, rodada aberta ou revisão desatualizada:** Aprovação recusada com `409 epic_state` / `409 round_open` / `409 technical_changed`.
- **CB02 - Falha no `git`/`gh`, setup de worktree ou agente:** O repositório fica `failed`, os concluídos são preservados e o épico registra `prepare_failed` com `prepare_error` nomeando o repositório («Falha ao preparar web: …») para retry seguro.
- **CB05 - Card sem repositório ou fora do conjunto afetado:** Em épico com mais de um repositório afetado, card sem `repository` falha a geração atomicamente com `Card sem repositório definido (<title>): informe repository entre <rótulos>` (`backend/app/services/epic_execution.py:636`), e referência desconhecida ou fora do conjunto falha com `Card cita repositório fora do épico: <ref>` (`backend/app/services/epic_execution.py:639`), deixando o épico em `prepare_failed` sem criar cards; **Tentar de novo** refaz a geração (`backend/tests/test_epic_repositories.py::test_multi_repo_generation_rejects_missing_or_unaffected_repository_and_retries`).
- **CB04 - Nenhum repositório afetado:** Sem decisão ativa que cite repositório do projeto, a aprovação é recusada com `409 no_affected_repositories` e o `ApproveDialog` pede para revisar as decisões (`backend/app/services/epics.py:174`, `backend/tests/test_epic_repositories.py::test_approval_without_affected_repositories_is_refused`).
- **CB03 - Runner legado (`protocol_version < 12`) em `generate_cards` com `effort`:** O `AgentRun` recebe `RunWarning` `effort_ignored` e a plataforma transmite aviso ao vivo via `EPIC_LOG` sem bloquear a geração de cards.

## 7. Definição de Pronto e Evidências de Referência
- **Critérios de Verificação:** Fluxo completo `approve -> prepare -> generate_cards -> executing`, ADRs determinísticas em `adr_dir`, `prepare/retry`, geração incremental `scope = "changed"`, `effort` em `EPIC_DISPATCH`/`agent_snapshot` e `type = "task"`.
- **Referências no Código:** `backend/app/api/v1/epics.py`, `backend/app/services/epics.py`, `backend/app/services/epic_repositories.py`, `backend/app/services/epic_execution.py`, `backend/alembic/versions/0064_optional_project_adrs.py`, `backend/tests/test_epic_repositories.py`, `runner/agentic_runner/executor.py`, `frontend/src/components/epic/ApproveDialog.tsx`, `frontend/src/components/epic/TasksTab.tsx`.
- **Specs e ADRs Associados:** `specs/029-epics-replace-deliveries/spec.md`, `specs/030-default-epic-agents/spec.md`, `docs/adr/0e59abf6-D1-modelo-de-dados-e-migracao-do-tipo-do-ca.md`, `docs/adr/f075e931-D7-esforco-no-contrato-de-despacho-e-protoc.md`, `docs/adr/f075e931-D10-aviso-de-esforco-ignorado-gerado-pela-pl.md`, `docs/adr/fefb9785-D1-criacao-atomica-do-card-epico-com-board.md`, `docs/adr/fefb9785-D7-exclusao-do-card-epico-de-metricas-progr.md`, `docs/adr/1e9a218d-D11-estado-do-epico-por-repositorio-e-revisa.md`, `docs/adr/1e9a218d-D12-preparacao-sequencial-encadeada-por-repo.md`, `docs/adr/1e9a218d-D13-branch-de-feature-adrs-e-pr-por-reposito.md`.
