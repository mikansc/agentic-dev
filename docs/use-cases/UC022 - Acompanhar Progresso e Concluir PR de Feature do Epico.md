# UC022 - Acompanhar Progresso e Concluir PR de Feature do Épico

## 1. Visão Geral
- **ID:** UC022
- **Domínio:** Ciclo de Vida de Épicos
- **Objetivo:** Acompanhar o progresso agregado dos cards vinculados ao épico em múltiplos quadros Kanban, finalizar automaticamente o Pull Request de feature quando o último card ativo é concluído ou excluído e monitorar seu merge na branch padrão até concluir o épico.
- **Superfícies de Acesso:** Interface Web (`/projects/:projectId/epics/:epicId/tarefas`, `EpicHeader`, `TasksTab`), API REST (`GET /api/v1/projects/{project_id}/epics/{epic_id}/progress`, `GET /api/v1/epics/{epic_id}/cards`), MCP (`get_epic`, `list_epic_cards`), Background Poller & WebSocket (`/ws/runners`, `/ws/clients`).

## 2. Atores e Permissões
- **Ator Principal:** Sistema / Orquestrador (transições automáticas de conclusão) e Usuário autenticado (acompanhamento).
- **Atores Secundários:** Local Runner (`finalize_pr`, `check_pr`), GitHub (`gh` CLI no runner).
- **Pré-condições de Permissão:** Leitura aberta a qualquer usuário autenticado; `finalize_pr` e `check_pr` são disparados automaticamente para um runner online que sirva o projeto.

## 3. Pré-condições
- Épico ativo em `status = "executing"` com `feature_branch` criada (para fluxo automático de PR de feature).
- Todos os cards vinculados ao épico foram arquivados (`is_archived = true` via coluna `production`) ou excluídos.

## 4. Pós-condições
- **Em caso de sucesso (`finalize_pr`):**
  - Épico passa para `status = "ready_for_merge"` (**Aguardando merge**).
  - Runner atualiza a descrição do PR de feature com o relatório completo em Markdown (objetivo, decisões técnicas e lista de cards com PRs) e retira o PR de rascunho (*ready for review*).
- **Em caso de sucesso (`check_pr` quando mergeado):**
  - `feature_pr_state` passa para `"merged"`, `status` passa para `"completed"` (**Concluído**), `completed_at` é gravado, worktrees do épico são liberadas (`WORKTREE_RELEASE`) e `EPIC_UPDATED` é transmitido.
- **Em caso de falha temporária:**
  - Erro fica visível em `prepare_error`, e o `pr_poller` tenta novamente no próximo ciclo de 30s ou ao conectar um runner.

## 5. Fluxo Principal
1. Na aba **Tarefas** (`TasksTab`) do épico, o usuário acompanha a barra de progresso (`done / total`), a tabela **Cards por coluna** agrupada por quadro/coluna (`GET .../progress`) e acessa links diretos para o Kanban filtrado por `?epic=<epicId>`.
2. À medida que cada card do épico chega à coluna final (`production`), seu PR é mergeado na `feature_branch` do épico (`UC027`) e o card é arquivado.
3. Quando o último card ativo vinculado ao épico é arquivado ou excluído, o orquestrador executa `epic_execution.on_card_closed`.
4. Detectando zero cards não arquivados restantes em um épico `executing` com `feature_branch`, o backend muda o épico para `status = "ready_for_merge"`, define `job_action = "finalize_pr"` e envia `EPIC_DISPATCH` (`finalize_pr`) com o corpo gerado por `report_markdown` (sem ocupar vaga de `max_parallel`).
5. O runner atualiza o PR no GitHub e o tira do estado rascunho (`gh pr ready`), respondendo `EPIC_FINISHED`.
6. Enquanto houver épicos em `ready_for_merge`, o `pr_poller` em segundo plano (a cada 30 segundos) e o evento de conexão/atualização de repositórios de um runner (`check_feature_prs`) disparam `EPIC_DISPATCH` (`check_pr`).
7. Quando `check_pr` retorna `pr_state = "merged"`, o backend marca `status = "completed"`, grava `completed_at`, libera a worktree do épico no runner (`WORKTREE_RELEASE`) e transmite `EPIC_UPDATED`.

## 6. Fluxos Alternativos
- **FA01 - PR fechado sem merge:**
  1. Se `check_pr` reportar `pr_state = "closed"`, `feature_pr_state` é atualizado para `"closed"`, o cabeçalho exibe o aviso `"PR fechado sem merge"` e o épico permanece em `ready_for_merge`.
- **FA02 - Card adicional vinculado após `ready_for_merge` ou arquivamento:**
  1. Enquanto o épico não estiver arquivado, um card ainda pode ser vinculado a ele no Backlog; os cards permanecem distribuídos por seus respectivos quadros.

## 7. Fluxos de Exceção e Erros
| Código / Status | Condição | Comportamento Esperado |
|---|---|---|
| `404 not_found` | Épico não pertence ao projeto ou não existe | Retorna `404`. |
| Falha no `gh` durante `finalize_pr` / `check_pr` | Sem runner online ou falha transitória de rede/GitHub | Grava `prepare_error`, mantém épico em `ready_for_merge` e repete automaticamente no próximo ciclo do `pr_poller`. |

## 8. Regras de Negócio
- **RN01:** Os jobs `finalize_pr` e `check_pr` comunicam-se apenas com o GitHub e não consomem vagas do limite `max_parallel` do runner.
- **RN02:** O acompanhamento dos cards ocorre no próprio Kanban filtrado (`?epic=<epicId>`); a aba **Tarefas** exibe apenas progresso consolidado e status de preparação.
- **RN03:** Ao concluir (`completed`), o backend envia `WORKTREE_RELEASE` para limpar a worktree `<data-dir>/worktrees/<project_id>/epics/<epic_id>` nos runners, preservando branches remotas e histórico.

## 9. Contratos e Referências Técnicas
- **Endpoints / Tools / Comandos / Mensagens WS:** `GET /api/v1/projects/{project_id}/epics/{epic_id}/progress`, `GET /api/v1/epics/{epic_id}/cards`, MCP `get_epic`, `list_epic_cards`, WS `EPIC_DISPATCH` (`finalize_pr`, `check_pr`), `EPIC_FINISHED`, `EPIC_UPDATED`, `WORKTREE_RELEASE`.
- **Modelos / Tabelas Principais:** `epics`, `task_cards`.
- **Arquivos de Referência no Código:** `backend/app/api/v1/epics.py`, `backend/app/services/epics.py`, `backend/app/services/epic_execution.py`, `backend/app/services/orchestrator.py`, `backend/app/main.py`, `frontend/src/components/epic/TasksTab.tsx`, `frontend/src/components/epic/EpicHeader.tsx`.
- **Specs e ADRs Relacionados:** `specs/029-epics-replace-deliveries/spec.md`, `specs/029-epics-replace-deliveries/adr-0019-epics-replace-deliveries.md`, `specs/028-runner-worktree-jobs/adr-0018-runner-job-worktrees.md`.
