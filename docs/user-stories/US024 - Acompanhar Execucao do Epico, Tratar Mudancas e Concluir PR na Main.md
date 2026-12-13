# US024 - Acompanhar Execução do Épico, Tratar Mudanças e Concluir PR na Main

## 1. Identificação e Enquadramento
- **ID:** US024
- **Épico / Domínio:** Ciclo de Vida de Épicos
- **Prioridade:** P1
- **Superfícies:** Interface Web (`/projects/:projectId/epics/:epicId/tarefas`, `EpicHeader`, `TasksTab`), API REST (`GET /api/v1/projects/{project_id}/epics/{epic_id}/progress`, `GET /api/v1/epics/{epic_id}/cards`), MCP (`get_epic`, `list_epic_cards`), Background (`pr_poller`) e WebSocket (`EPIC_DISPATCH`, `EPIC_FINISHED`, `EPIC_UPDATED`, `WORKTREE_RELEASE`)
- **Casos de Uso Relacionados:** [UC022](../use-cases/UC022%20-%20Acompanhar%20Progresso%20e%20Concluir%20PR%20de%20Feature%20do%20Epico.md)

## 2. História de Usuário
> **Como** membro coordenando a entrega de um épico,
> **Quero** visualizar o progresso agregado dos seus cards nos quadros Kanban, ver o PR de feature sair automaticamente de rascunho com relatório completo quando o último card terminar e acompanhar a transição automática ao mergear na `main`,
> **Para que** eu tenha visibilidade do avanço em todos os quadros e encerre o ciclo de vida até a `main` sem atualizar manualmente descrições de PR ou limpar worktrees.

## 3. Contexto e Motivação
- Cards de um épico podem percorrer vários quadros Kanban; agregar progresso na aba **Tarefas** e automatizar `finalize_pr` + polling de `check_pr` fecha o loop de engenharia ponta a ponta (`specs/029`, `specs/028/adr-0018`).

## 4. Critérios de Aceitação (Dado / Quando / Então)
### CA01 - Painel de progresso agregado por quadro e coluna
- **Dado** um épico ativo com cards vinculados em um ou mais quadros Kanban,
- **Quando** o usuário abre a aba **Tarefas** (`GET .../progress`),
- **Então** visualiza a barra de progresso (`done / total`), a tabela **Cards por coluna** agrupada por quadro/coluna e links diretos para o Kanban filtrado por `?epic=<epicId>`.

### CA02 - Finalização automática do PR de feature ao concluir todos os cards
- **Dado** um épico em `executing` com `feature_branch` quando o último card ativo é arquivado na coluna `production` ou excluído,
- **Quando** `epic_execution.on_card_closed` detecta zero cards não arquivados restantes,
- **Então** o épico muda para `ready_for_merge` (**Aguardando merge**) e despacha `finalize_pr` (sem ocupar vaga de `max_parallel`) para o Runner atualizar a descrição do PR com `report_markdown` e marcá-lo pronto para revisão (`gh pr ready`).

### CA03 - Conclusão automática após merge do PR na branch padrão
- **Dado** um épico em `ready_for_merge`,
- **Quando** o `pr_poller` (a cada 30s) ou conexão de Runner executa `check_pr` e detecta `pr_state = "merged"`,
- **Então** o backend atualiza `feature_pr_state = "merged"`, `status = "completed"` (**Concluído**), grava `completed_at`, envia `WORKTREE_RELEASE` para limpar a worktree `/epics/<epic_id>` e emite `EPIC_UPDATED`.

## 5. Regras e Restrições de Negócio
- **RN01:** Jobs `finalize_pr` e `check_pr` não consomem vagas de `max_parallel` do Runner.
- **RN02:** Enquanto o épico não estiver arquivado, ainda é possível vincular novos cards avulsos a ele a partir do Backlog.
- **RN03:** O `WORKTREE_RELEASE` remove apenas a worktree local temporária do épico nos Runners, mantendo branches remotas e histórico.

## 6. Cenários de Borda e Segurança
- **CB01 - PR fechado no GitHub sem merge:** `check_pr` atualiza `feature_pr_state = "closed"`, `EpicHeader` exibe o aviso `"PR fechado sem merge"` e o épico permanece em `ready_for_merge`.
- **CB02 - Sem Runner online no momento de `finalize_pr`:** `prepare_error` registra a indisponibilidade e o `pr_poller` retoma automaticamente quando um Runner conectar.

## 7. Definição de Pronto e Evidências de Referência
- **Critérios de Verificação:** Progresso multi-quadro, filtro `?epic=`, disparo automático de `finalize_pr` ao fechar último card, transição `ready_for_merge -> completed` por `check_pr` e limpeza `WORKTREE_RELEASE`.
- **Referências no Código:** `backend/app/api/v1/epics.py`, `backend/app/services/epic_execution.py`, `backend/app/services/orchestrator.py`, `backend/app/main.py`, `frontend/src/components/epic/TasksTab.tsx`, `frontend/src/components/epic/EpicHeader.tsx`.
- **Specs e ADRs Associados:** `specs/029-epics-replace-deliveries/spec.md`, `specs/029-epics-replace-deliveries/adr-0019-epics-replace-deliveries.md`, `specs/028-runner-worktree-jobs/adr-0018-runner-job-worktrees.md`.
