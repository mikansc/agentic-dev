# US023 - Aprovar Épico e Preparar Feature Branch, ADRs, PR e Cards

## 1. Identificação e Enquadramento
- **ID:** US023
- **Épico / Domínio:** Ciclo de Vida de Épicos
- **Prioridade:** P1
- **Superfícies:** Interface Web (`ApprovalBar` → `ApproveDialog`, `TasksTab`), API REST (`POST /api/v1/projects/{project_id}/epics/{epic_id}/approve`, `POST .../prepare/retry`, `POST .../cards/generate`), MCP (`approve_epic`, `retry_epic_preparation`, `generate_epic_cards_for_changes`), WebSocket (`EPIC_DISPATCH`, `EPIC_FINISHED`, `EPIC_LOG`, `EPIC_UPDATED`, `CARD_UPDATED`, `SLOT_QUEUE`)
- **Casos de Uso Relacionados:** [UC021](../use-cases/UC021%20-%20Aprovar%20Epico%20e%20Preparar%20Feature%20Branch,%20ADRs%20e%20Cards.md)

## 2. História de Usuário
> **Como** membro aprovando o plano técnico de um épico,
> **Quero** escolher o quadro Kanban destino e aprovar o épico para que o sistema crie a feature branch, grave as ADRs aprovadas, abra o PR em rascunho e gere os cards executáveis no Backlog,
> **Para que** a arquitetura aprovada vire código versionado e tarefas rastreáveis prontas para execução sem trabalho manual de setup.

## 3. Contexto e Motivação
- Conectar a aprovação humana de arquitetura diretamente à criação determinística de `epic/<id8>-<slug>`, arquivos `.md` de ADRs em `adr_dir` e cards rastreáveis a `requirement_refs`/`decision_keys` fecha a lacuna entre especificação e execução (`specs/029`, `specs/030`, `docs/adr/0e59abf6-D1`).

## 4. Critérios de Aceitação (Dado / Quando / Então)
### CA01 - Aprovação com seleção de quadro Kanban e preparação no Runner
- **Dado** um épico ativo em `planning`, sem `product_in_review` nem rodada aberta, com todas as decisões ativas aprovadas e `revision` atualizada,
- **Quando** o usuário aciona **Aprovar épico**, confirma ou ajusta o quadro destino no `ApproveDialog` (pré-selecionado em `epic.target_board_id` definido na criação do épico, ou no quadro padrão) e confirma (`POST .../approve`),
- **Então** o épico vai para `preparing`, os runners do aprovador criam a worktree `/epics/<epic_id>`, a branch `epic/<id8>-<slug>`, gravam deterministicamente as ADRs em `<adr_dir>/<id8>-<key>-<slug>.md`, abrem o PR draft via `gh` e disparam `generate_cards` (`scope = "all"`, levando `StepSpec.effort` e registrando `effort` no `agent_snapshot` do `AgentRun`).

### CA02 - Geração automática de cards rastreáveis no Backlog
- **Dado** a resposta do agente `card_generation` (recuperada via `Instructor`/`LiteLLM` se necessário),
- **Quando** o backend processa `EPIC_FINISHED` de `generate_cards`,
- **Então** cria os cards atomicamente no Backlog do `target_board_id` com `type = "task"`, `requested_by_id = epic.requested_by_id`, `requirement_refs` e `decision_keys` válidas, move o épico para `executing`, dispara `trigger_column` se Backlog tiver agentes e emite `EPIC_UPDATED` e `CARD_UPDATED`.

### CA03 - Recuperação de falha (`prepare_failed`) e geração incremental após revisão
- **Dado** falha no `prepare`/`update_adrs`/`generate_cards`, ou reaprovação após revisão de decisões (`cards_generated_revision < approved_revision`),
- **Quando** o usuário aciona **Tentar de novo** (`POST .../prepare/retry`) ou **Gerar cards para as mudanças** (`POST .../cards/generate`),
- **Então** a etapa exata que falhou é re-enfileirada, ou novos cards são gerados com `scope = "changed"` considerando `existing_cards` (apenas cards filhos `type != "epic"`, excluindo o card controlador do épico) para evitar duplicatas.

## 5. Regras e Restrições de Negócio
- **RN01:** As ADRs são escritas pelo Runner exatamente com o texto das versões aprovadas das decisões, nunca reinterpretadas pelo agente.
- **RN02:** Todos os cards gerados na preparação ou por mudanças nascem com `type = "task"` (`Tarefa`), descartando eventuais `decision_keys` inexistentes com log de aviso.
- **RN03:** `prepare`, `update_adrs` e `generate_cards` respeitam a fila de vagas `max_parallel` e acionam `waiting_clone` (`US034`) caso falte o clone local.

## 6. Cenários de Borda e Segurança
- **CB01 - Decisão em `Revisar`, rodada aberta ou revisão desatualizada:** Aprovação recusada com `409 epic_state` / `409 round_open` / `409 technical_changed`.
- **CB02 - Falha no `git`/`gh`, setup de worktree ou agente:** Épico registra `prepare_failed` e exibe `prepare_error` acionável para retry seguro.
- **CB03 - Runner legado (`protocol_version < 12`) em `generate_cards` com `effort`:** O `AgentRun` recebe `RunWarning` `effort_ignored` e a plataforma transmite aviso ao vivo via `EPIC_LOG` sem bloquear a geração de cards.

## 7. Definição de Pronto e Evidências de Referência
- **Critérios de Verificação:** Fluxo completo `approve -> prepare -> generate_cards -> executing`, ADRs determinísticas em `adr_dir`, `prepare/retry`, geração incremental `scope = "changed"`, `effort` em `EPIC_DISPATCH`/`agent_snapshot` e `type = "task"`.
- **Referências no Código:** `backend/app/api/v1/epics.py`, `backend/app/services/epics.py`, `backend/app/services/epic_execution.py`, `runner/agentic_runner/executor.py`, `frontend/src/components/epic/ApproveDialog.tsx`, `frontend/src/components/epic/TasksTab.tsx`.
- **Specs e ADRs Associados:** `specs/029-epics-replace-deliveries/spec.md`, `specs/030-default-epic-agents/spec.md`, `docs/adr/0e59abf6-D1-modelo-de-dados-e-migracao-do-tipo-do-ca.md`, `docs/adr/f075e931-D7-esforco-no-contrato-de-despacho-e-protoc.md`, `docs/adr/f075e931-D10-aviso-de-esforco-ignorado-gerado-pela-pl.md`, `docs/adr/fefb9785-D1-criacao-atomica-do-card-epico-com-board.md`, `docs/adr/fefb9785-D7-exclusao-do-card-epico-de-metricas-progr.md`.
