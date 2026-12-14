# UC021 - Aprovar Épico e Preparar Feature Branch, ADRs e Cards

## 1. Visão Geral
- **ID:** UC021
- **Domínio:** Ciclo de Vida de Épicos
- **Objetivo:** Aprovar o épico técnico após validação de todas as decisões, escolher o quadro Kanban de destino, orquestrar no Local Runner a criação/atualização da feature branch `epic/<id8>-<slug>` com os arquivos de ADR e PR em rascunho, e gerar automaticamente os cards no Backlog via agente de geração de cards.
- **Superfícies de Acesso:** Interface Web (`ApprovalBar` → `ApproveDialog`, aba **Tarefas** → `TasksTab`), API REST (`POST /api/v1/projects/{project_id}/epics/{epic_id}/approve`, `POST .../prepare/retry`, `POST .../cards/generate`), MCP (`approve_epic`, `retry_epic_preparation`, `generate_epic_cards_for_changes`), WebSocket (`/ws/runners`, `/ws/clients`).

## 2. Atores e Permissões
- **Ator Principal:** Usuário autenticado (membro ou administrador).
- **Atores Secundários:** Local Runner do usuário aprovador (`EPIC_DISPATCH`), Agente do pipeline **Geração de cards** (preset `Gerador de cards`), GitHub CLI (`gh`) no runner, Serviço `structured_output`.
- **Pré-condições de Permissão:** Exige acesso ao repositório (`require_dispatch_access`) e token `write` via PAT/MCP; os jobs de preparação rodam exclusivamente nos runners de quem aprovou (ou repetiu/gerou mudanças).

## 3. Pré-condições
- Épico ativo em `status = "planning"`, sem `product_in_review`, sem rodada técnica aberta e com pelo menos uma decisão ativa, todas aprovadas (`review_state = "approved"`).
- `revision` informada coincide com `epic.technical_revision`.
- Para geração de cards: pipeline `card_generation` possui agente compatível (`can_write = false`, auto-semeado com `"Gerador de cards"` se vazio).

## 4. Pós-condições
- **Em caso de sucesso (1ª aprovação):**
  - `approved_at`, `approved_by_id`, `approved_revision`, `target_board_id` e `requested_by_id` gravados.
  - Runner cria feature branch `epic/<id8>-<slug>` a partir do `default_branch`, grava arquivos `<adr_dir>/<id8>-<key>-<slug>.md` para cada decisão com ADR, faz push e abre PR de feature em rascunho (`draft`).
  - Agente `card_generation` lê PRD, decisões e repositório na worktree `/epics/<epic_id>` e devolve envelope `cards` (com recuperação `Instructor`/`LiteLLM` se necessário).
  - Cards criados atomicamente no Backlog do `target_board_id` com `type = "task"`, `requirement_refs`, `decision_keys` válidas e `requested_by_id = epic.requested_by_id`, disparando `trigger_column` se Backlog tiver agentes.
  - Épico passa para `status = "executing"` e `cards_generated_revision = approved_revision`.
- **Em caso de sucesso (reaprovação após revisão):**
  - Executa `update_adrs` na feature branch existente e volta a `executing` mantendo cards atuais; o usuário pode acionar **Gerar cards para as mudanças** (`scope = "changed"`) para criar apenas cards incrementais para decisões alteradas.
- **Em caso de falha:**
  - Épico entra em `status = "prepare_failed"` com `prepare_error` detalhado e preservação da ação pendente (`prepare`, `update_adrs` ou `generate_cards`) para permitir **Tentar de novo**.

## 5. Fluxo Principal
1. Com todas as decisões em **Aprovado**, o usuário clica em **Aprovar épico** na `ApprovalBar`.
2. O modal `ApproveDialog` lista os quadros Kanban do projeto (pré-selecionando `epic.target_board_id` já definido na criação do épico, ou o quadro padrão) e o usuário confirma.
3. O frontend envia `POST /api/v1/projects/{project_id}/epics/{epic_id}/approve` com `{revision, board_id}`.
4. O backend valida pré-condições, grava aprovação, muda status para `preparing`, define `job_action = "prepare"` (ou `"update_adrs"` se `epic.feature_branch` já existir) e enfileira o job no orquestrador (ocupando slot em `max_parallel` e aguardando na fila do projeto se necessário).
5. Quando há runner compatível com clone e vaga livre, o backend envia `EPIC_DISPATCH` (`prepare`). O runner cria a worktree em `<data-dir>/worktrees/<project_id>/epics/<epic_id>`, executa `worktree_setup_command` (se configurado), cria a branch `epic/<id8>-<slug>`, grava as ADRs em `adr_dir`, comita, faz push, cria o PR draft via `gh` e devolve `EPIC_FINISHED` (transmitindo `EPIC_LOG` ao vivo).
6. Ao receber `EPIC_FINISHED` de `prepare`, o backend registra `feature_branch`, `feature_pr_url`, `feature_pr_state = "open"` e muda `job_action` para `generate_cards` (`scope = "all"`), despachando `EPIC_DISPATCH` para o agente gerador de cards na mesma worktree do épico (levando `StepSpec.effort` e gravando `effort` em `AgentRun.agent_snapshot`; se o runner for `< v12` e houver `effort`, registra `RunWarning` `effort_ignored` no `AgentRun` e transmite aviso ao vivo via `EPIC_LOG`, sem persistir linha de log).
7. Ao receber `EPIC_FINISHED` de `generate_cards`, o backend parseia (ou normaliza via `Instructor`/`LiteLLM`) o envelope de cards, aloca números no quadro alvo, cria os cards como `task` vinculados ao épico, atualiza `cards_generated_revision`, move o épico para `executing`, chama `trigger_column` para os cards criados e emite `EPIC_UPDATED` e `CARD_UPDATED`.

## 6. Fluxos Alternativos
- **FA01 - Tentar preparação novamente (`POST .../prepare/retry`):**
  1. Se `prepare`, `update_adrs` ou `generate_cards` falhar (`prepare_failed`), a aba **Tarefas** exibe o motivo (`prepare_error`) e o botão **Tentar de novo**, que re-enfileira exatamente a etapa que falhou nas máquinas de quem acionou.
- **FA02 - Reaprovação e geração incremental de cards (`POST .../cards/generate`):**
  1. Após nova rodada de revisão e reaprovação, `update_adrs` atualiza apenas as ADRs e marca o épico como `executing` com `cards_generated_revision < approved_revision`.
  2. Na aba **Tarefas**, aparece o botão **Gerar cards para as mudanças**, disparando `generate_cards` com `scope = "changed"` e lista de `existing_cards` (filtrando `type != "epic"` para excluir o card controlador do épico) para evitar duplicação.
- **FA03 - Falta de clone ou vaga no runner durante preparação:**
  1. Os jobs `prepare`, `update_adrs` e `generate_cards` participam da fila global de vagas do projeto (`waiting_slot` / `queued`) e da detecção automática de clone ausente (`waiting_clone`, abrindo o modal de confirmação de clone `UC032`).

## 7. Fluxos de Exceção e Erros
| Código / Status | Condição | Comportamento Esperado |
|---|---|---|
| `404 board_not_found` | Quadro destino não pertence ao projeto ou não existe | Recusa aprovação. |
| `409 epic_state` | Épico não está em `planning`, sem decisões, ou há decisão em `Revisar` | Recusa aprovação explicando o impedimento. |
| `409 round_open` / `409 product_in_review` | Rodada técnica aberta ou produto em revisão | Bloqueia aprovação até fechamento/confirmação. |
| `409 technical_changed` | `revision` desatualizada | Solicita recarregar antes de aprovar. |
| `prepare_failed` (assíncrono) | Falha no `git`/`gh`, comando de setup, agente gerador sem saída recuperável, harness ausente ou clone recusado | Grava `prepare_error` e aguarda acionamento de **Tentar de novo**. |

## 8. Regras de Negócio
- **RN01:** As ADRs são gravadas deterministicamente pelo runner com o conteúdo das versões aprovadas das decisões em `<adr_dir>/<id8>-<key>-<slug>.md` (não são reescritas pelo agente).
- **RN02:** Todos os cards gerados na preparação ou geração por mudanças nascem com `type = "task"` (`Tarefa`), herdando `requested_by_id` do usuário que aprovou/disparou e rastreando `requirement_refs` e `decision_keys` válidas.
- **RN03:** Chaves de decisão desconhecidas retornadas pelo gerador são descartadas com aviso em log para manter consistência referencial.

## 9. Contratos e Referências Técnicas
- **Endpoints / Tools / Comandos / Mensagens WS:** `POST /api/v1/projects/{project_id}/epics/{epic_id}/approve`, `POST .../prepare/retry`, `POST .../cards/generate`, MCP `approve_epic`, `retry_epic_preparation`, `generate_epic_cards_for_changes`, WS `EPIC_DISPATCH`, `EPIC_FINISHED`, `EPIC_LOG`, `EPIC_UPDATED`, `SLOT_QUEUE`.
- **Modelos / Tabelas Principais:** `epics`, `tech_decisions`, `tech_decision_versions`, `task_cards`, `agent_runs`, `usage_records`.
- **Arquivos de Referência no Código:** `backend/app/api/v1/epics.py`, `backend/app/services/epics.py`, `backend/app/services/epic_execution.py`, `backend/app/services/orchestrator.py`, `runner/agentic_runner/executor.py`, `frontend/src/components/epic/ApprovalBar.tsx`, `frontend/src/components/epic/ApproveDialog.tsx`, `frontend/src/components/epic/TasksTab.tsx`.
- **Specs e ADRs Relacionados:** `specs/029-epics-replace-deliveries/spec.md`, `specs/029-epics-replace-deliveries/adr-0019-epics-replace-deliveries.md`, `specs/030-default-epic-agents/spec.md`, `docs/adr/0e59abf6-D1-modelo-de-dados-e-migracao-do-tipo-do-ca.md`, `docs/adr/f075e931-D7-esforco-no-contrato-de-despacho-e-protoc.md`, `docs/adr/f075e931-D10-aviso-de-esforco-ignorado-gerado-pela-pl.md`, `docs/adr/fefb9785-D1-criacao-atomica-do-card-epico-com-board.md`, `docs/adr/fefb9785-D7-exclusao-do-card-epico-de-metricas-progr.md`.
