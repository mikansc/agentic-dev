# UC023 - Consultar Relatório e Arquivar Épico Permanentemente

## 1. Visão Geral
- **ID:** UC023
- **Domínio:** Ciclo de Vida de Épicos
- **Objetivo:** Permitir consultar o relatório consolidado de um épico (imprimível em PDF pelo navegador) e arquivar permanentemente o épico com justificativa, congelando um snapshot imutável de auditoria na mesma transação e tornando o épico e seus cards somente leitura.
- **Superfícies de Acesso:** Interface Web (`EpicHeader` → **Arquivar**, `/projects/:projectId/epics/archive`, `EpicReport`), API REST (`GET /api/v1/projects/{project_id}/epics/{epic_id}/report`, `POST .../archive`, `POST .../unarchive`, `GET /api/v1/projects/{project_id}/epics/archived`), MCP (`get_epic_report`, `archive_epic` com `confirm=true`).

## 2. Atores e Permissões
- **Ator Principal:** Usuário autenticado (membro ou administrador).
- **Atores Secundários:** Browser Clients (`EPIC_UPDATED`), Local Runners (`WORKTREE_RELEASE`).
- **Pré-condições de Permissão:** Qualquer usuário autenticado pode consultar relatórios e arquivar épicos (requer escopo `write` em PAT/MCP e `confirm=true` no MCP). Desarquivamento é bloqueado para **todos** os usuários, inclusive administradores.

## 3. Pré-condições
- Para arquivar: o épico não está arquivado (`archived_at IS NULL`), não está com produto em revisão (`product_in_review = false`) e não possui jobs de épico ou cards ativos em `running`, `queued`, `waiting_slot` ou `AgentRun` `pending`/`running`.
- Motivo do arquivamento informado (`reason` não vazio).

## 4. Pós-condições
- **Em caso de sucesso:**
  - `epics.archived_at`, `archived_by`, `archived_by_id` e `archive_reason` gravados via update condicional atômico.
  - Registro adicionado em `epic_archive_events` (`action = "archive"`).
  - Relatório completo congelado na mesma transação em `epics.report_snapshot` (`schema_version: 2`, `generated_at`, `backfilled: false`, `report`).
  - Épico sai da aba **Ativos** e passa para **Arquivo**; todos os seus cards saem dos quadros Kanban e ficam somente leitura.
  - Eventos `EPIC_UPDATED` e `WORKTREE_RELEASE` (para worktree do épico e de seus cards) emitidos.
- **Em caso de falha:**
  - Se a geração do snapshot falhar, toda a transação é revertida e o épico não é arquivado.

## 5. Fluxo Principal
1. No cabeçalho do épico (`EpicHeader`), o usuário clica em **Arquivar**, abrindo `ArchiveDialog` para informar o motivo do arquivamento.
2. Ao confirmar, o frontend envia `POST /api/v1/projects/{project_id}/epics/{epic_id}/archive` com `{reason}`.
3. O backend valida `ensure_active` e `_ensure_idle` (verificando ausência de `AgentRun` pendentes/em curso e cards em `running`/`queued`/`waiting_slot`).
4. O backend executa atualização condicional (`WHERE archived_at IS NULL`), insere evento em `epic_archive_events`, constrói o relatório completo (`epic_report.build_report`, filtrando `TaskCard.type != CardType.EPIC` para `cards`, `cards_total`, `cards_done` e seleção de `card_ids`), grava o JSON em `epics.report_snapshot` e comita tudo na mesma transação.
5. O backend emite `EPIC_UPDATED` (`archived: true`) e envia `WORKTREE_RELEASE` aos runners para remover worktrees do épico e dos seus cards.
6. Ao abrir um épico na aba **Arquivo** (`/projects/:id/epics/archive` → `/epics/:epicId`), `EpicPage` renderiza `EpicReport` com motivo, PRD, épico técnico, resumo das execuções, último resultado de cada agente (incluindo eventual `effort` do snapshot em `RunResult` e aviso `effort_ignored`) e lista de cards, oferecendo botão **Imprimir** (`window.print()`) para geração de PDF pelo navegador.

## 6. Fluxos Alternativos
- **FA01 - Consulta de relatório de épico ainda ativo vs arquivado (`GET .../report`):**
  1. Para épico ativo, `epic_report.build_report` monta os dados em tempo real.
  2. Para épico já arquivado, o relatório é lido exclusivamente de `epic.report_snapshot` (garantindo imutabilidade mesmo que agentes ou configurações mudem depois); o adaptador `SNAPSHOT_SCHEMAS[2]` normaliza eventual `epic.status == "ready_for_merge"` legado para `"executing"` na leitura; se o snapshot estiver ausente por legado, é preenchido via `backfilled: true` uma única vez.
- **FA02 - Tentativa de desarquivamento (`POST .../unarchive`):**
  1. Qualquer tentativa de desarquivar (inclusive por administradores) responde imediatamente `409 epic_archive_permanent`.

## 7. Fluxos de Exceção e Erros
| Código / Status | Condição | Comportamento Esperado |
|---|---|---|
| `409 epic_archived` | Tentativa de arquivar épico já arquivado ou editar algo dele | Recusa operação mantendo imutabilidade. |
| `409 epic_busy` | Existem runs ou cards em execução/fila/aguardando vaga | Recusa arquivamento retornando lista `active` (`jobs` e `cards`). |
| `409 epic_archive_permanent` | Chamada a `POST .../unarchive` | Recusa permanentemente para todos os perfis. |
| `422 validation_error` | Motivo vazio ou ausente | Rejeita solicitação. |

## 8. Regras de Negócio
- **RN01:** O arquivamento de épicos é permanente e irreversível; o histórico de desarquivamentos antigos (`unarchive`) continua legível apenas em eventos antigos.
- **RN02:** Na UI, o botão **Arquivar** fica bloqueado quando `product_in_review = true` para evitar deixar a conversa de produto reaberta sem épico ativo.
- **RN03:** O `report_snapshot` é imutável (`WHERE report_snapshot IS NULL`) e nunca é reescrito após gravado; a compatibilidade com snapshots históricos ocorre na leitura via `SNAPSHOT_SCHEMAS`.
- **RN04:** O relatório exclui o card controlador `type = "epic"` das contagens e da lista de cards entregues.

## 9. Contratos e Referências Técnicas
- **Endpoints / Tools / Comandos / Mensagens WS:** `GET /api/v1/projects/{project_id}/epics/archived`, `GET .../report`, `POST .../archive`, `POST .../unarchive`, MCP `list_epics`, `get_epic_report`, `archive_epic`, WS `EPIC_UPDATED`, `WORKTREE_RELEASE`.
- **Modelos / Tabelas Principais:** `epics` (`report_snapshot`), `epic_archive_events`.
- **Arquivos de Referência no Código:** `backend/app/api/v1/epics.py`, `backend/app/services/epic_archive.py`, `backend/app/services/epic_report.py`, `backend/app/schemas/epic_report.py`, `frontend/src/components/epic/ArchiveDialog.tsx`, `frontend/src/components/epic/EpicReport.tsx`, `frontend/src/components/epic/EpicActions.tsx`.
- **Specs e ADRs Relacionados:** `specs/004-archive-delete-deliveries/spec.md`, `specs/004-archive-delete-deliveries/adr-0003-delivery-archive-and-permissions.md`, `specs/007-editable-delivery-phases/adr-0005-editable-delivery-phases.md`, `specs/029-epics-replace-deliveries/spec.md`, `docs/adr/f075e931-D7-esforco-no-contrato-de-despacho-e-protoc.md`, `docs/adr/f075e931-D10-aviso-de-esforco-ignorado-gerado-pela-pl.md`, `docs/adr/fefb9785-D6-remocao-de-ready-for-merge-e-polling-de.md`, `docs/adr/fefb9785-D7-exclusao-do-card-epico-de-metricas-progr.md`.
