# US025 - Arquivar Épico Permanentemente e Consultar Relatório Auditável

## 1. Identificação e Enquadramento
- **ID:** US025
- **Épico / Domínio:** Ciclo de Vida de Épicos
- **Prioridade:** P1
- **Superfícies:** Interface Web (`EpicHeader` → `ArchiveDialog`, `/projects/:projectId/epics/archive`, `EpicReport`), API REST (`GET .../epics/{epic_id}/report`, `POST .../epics/{epic_id}/archive`, `POST .../epics/{epic_id}/unarchive`, `GET .../epics/archived`), MCP (`get_epic_report`, `archive_epic` com `confirm=true`), WebSocket (`EPIC_UPDATED`, `WORKTREE_RELEASE`)
- **Casos de Uso Relacionados:** [UC023](../use-cases/UC023%20-%20Consultar%20Relatorio%20e%20Arquivar%20Epico%20Permanentemente.md)

## 2. História de Usuário
> **Como** membro encerrando ou consultando um épico finalizado/cancelado,
> **Quero** arquivar permanentemente o épico informando o motivo — congelando um relatório auditável imutável e imprimível em PDF — e consultar relatórios arquivados mesmo após mudanças futuras de agentes ou quadros,
> **Para que** o histórico de decisões, execuções e entregas permaneça fiel e protegido contra alterações posteriores.

## 3. Contexto e Motivação
- A partir da feature `007-editable-delivery-phases`, o desarquivamento foi definitivamente abolido e o relatório passou a ser congelado atomicamente em `report_snapshot` no momento do arquivamento (`specs/004`, `specs/007/adr-0005`, `specs/029`).

## 4. Critérios de Aceitação (Dado / Quando / Então)
### CA01 - Arquivamento permanente com snapshot transacional
- **Dado** um épico ativo sem `product_in_review` e sem jobs/cards em andamento (`_ensure_idle`),
- **Quando** o usuário clica em **Arquivar**, informa motivo não vazio e confirma (`POST .../archive` ou MCP `archive_epic` com `confirm=true`),
- **Então** o sistema executa update condicional (`WHERE archived_at IS NULL`), registra evento em `epic_archive_events`, congela `epics.report_snapshot` (`schema_version: 2`, `backfilled: false`) na mesma transação, oculta os cards dos quadros tornando-os somente leitura, envia `WORKTREE_RELEASE` aos Runners e emite `EPIC_UPDATED`.

### CA02 - Consulta de relatório imutável e exportação PDF
- **Dado** um épico na aba **Arquivo** (`/projects/:id/epics/archive`) ou relatório consultado via API/MCP (`GET .../report` / `get_epic_report`),
- **Quando** aberto,
- **Então** `EpicReport` renderiza motivo, quem/quando arquivou, PRD (com botão **Copiar Markdown**), decisões técnicas, resumo de execuções, último resultado de cada agente (exibindo o `effort` do snapshot em `RunResult` quando presente e eventual aviso `effort_ignored`) e lista de cards filhos (`type != "epic"`) diretamente de `report_snapshot`, oferecendo botão **Imprimir** (`window.print()`) para PDF.

### CA03 - Impossibilidade absoluta de desarquivamento
- **Dado** qualquer usuário (inclusive administrador) chamando `POST .../epics/{epic_id}/unarchive`,
- **Quando** a requisição chega ao backend,
- **Então** é sempre recusada com `409 epic_archive_permanent`.

## 5. Regras e Restrições de Negócio
- **RN01:** Épicos e todos os seus cards tornam-se estritamente somente leitura após o arquivamento (`409 epic_archived`).
- **RN02:** Se a geração do snapshot falhar durante o arquivamento, toda a transação é revertida e o épico permanece ativo.
- **RN03:** Caso haja jobs ou cards do épico em `running`, `queued`, `waiting_slot` ou `pending`, o arquivamento é recusado com `409 epic_busy`.

## 6. Cenários de Borda e Segurança
- **CB01 - Produto em revisão (`product_in_review = true`):** Botão **Arquivar** bloqueado na UI e recusa no backend para não deixar conversa reaberta órfã.
- **CB02 - Épicos arquivados legados sem snapshot prévio ou com status histórico:** Ao abrir `GET .../report`, o sistema realiza preenchimento único (`WHERE report_snapshot IS NULL`) com `backfilled: true` sem sobrescrever snapshots existentes, e o adaptador `SNAPSHOT_SCHEMAS[2]` normaliza `epic.status == "ready_for_merge"` legado para `"executing"` na leitura.

## 7. Definição de Pronto e Evidências de Referência
- **Critérios de Verificação:** Snapshot transacional atômico, bloqueios `epic_busy`/`product_in_review`/`epic_archive_permanent`, modo PDF imprimível e liberação de worktrees.
- **Referências no Código:** `backend/app/api/v1/epics.py`, `backend/app/services/epic_archive.py`, `backend/app/services/epic_report.py`, `backend/app/schemas/epic_report.py`, `frontend/src/components/epic/ArchiveDialog.tsx`, `frontend/src/components/epic/EpicReport.tsx`.
- **Specs e ADRs Associados:** `specs/004-archive-delete-deliveries/spec.md`, `specs/007-editable-delivery-phases/adr-0005-editable-delivery-phases.md`, `specs/029-epics-replace-deliveries/spec.md`, `docs/adr/f075e931-D7-esforco-no-contrato-de-despacho-e-protoc.md`, `docs/adr/f075e931-D10-aviso-de-esforco-ignorado-gerado-pela-pl.md`, `docs/adr/fefb9785-D6-remocao-de-ready-for-merge-e-polling-de.md`, `docs/adr/fefb9785-D7-exclusao-do-card-epico-de-metricas-progr.md`.
