# UC019 - Criar e Editar PRD de Épico Diretamente

## 1. Visão Geral
- **ID:** UC019
- **Domínio:** Ciclo de Vida de Épicos
- **Objetivo:** Permitir criar um épico diretamente com PRD já aprovado pelo criador (sem passar pelo Discover), visualizar a aba **Produto**, editar título/objetivo/PRD enquanto em planejamento e copiar o Markdown do PRD para a área de transferência.
- **Superfícies de Acesso:** Interface Web (`/projects/:projectId/epics`, `/projects/:projectId/epics/:epicId/produto`), API REST (`POST /api/v1/projects/{project_id}/epics`, `GET /api/v1/projects/{project_id}/epics`, `GET/PATCH /api/v1/projects/{project_id}/epics/{epic_id}`), MCP (`create_epic`, `list_epics`, `get_epic`).

## 2. Atores e Permissões
- **Ator Principal:** Usuário autenticado (membro ou administrador).
- **Atores Secundários:** Browser Clients (`EPIC_UPDATED`, `CARD_UPDATED`).
- **Pré-condições de Permissão:** Qualquer usuário autenticado pode criar e editar épicos ativos (requer escopo `write` em PAT/MCP para criação/edição).

## 3. Pré-condições
- Projeto existe.
- Para edição de PRD (`prd`): o épico está ativo (não arquivado) e em `status = "planning"`.

## 4. Pós-condições
- **Em caso de sucesso:**
  - Épico criado com `status = "planning"`, `target_board_id`, `prd_approved_at = utcnow()` e `prd_approved_by_id = user.id` (ou atualizado via `PATCH`), e card controlador `TaskCard` (`type = "epic"`, `column = "backlog"`, `status = "idle"`, `agentic_execution = false`) criado atomicamente no quadro selecionado sem disparo de `trigger_column`.
  - Eventos `EPIC_UPDATED` e `CARD_UPDATED` broadcastados ao projeto; usuário redirecionado para `/projects/:id/epics/:epicId`.
- **Em caso de falha:**
  - Nenhuma alteração aplicada; tentativas de editar PRD fora de `planning` ou em épico arquivado são bloqueadas.

## 5. Fluxo Principal
1. O usuário abre a aba **Épicos** (`/projects/:id/epics`), que exibe a lista de épicos ativos com estado e barra de progresso (`cards_done / cards_total`).
2. Para trabalho que já possui PRD pronto, clica em **Novo épico** (`NewEpic` em `EpicsView`), preenche título, objetivo opcional, PRD em Markdown (idealmente numerando requisitos `RF-NN`, `RNF-NN` e histórias `US-NN`), seleciona opcionalmente o quadro no seletor **Quadro dos cards** (`board_id`, padrão: quadro default do projeto) e clica em **Criar épico**.
3. O frontend envia `POST /api/v1/projects/{project_id}/epics` com `{title, objective, prd, board_id?}`.
4. O backend chama `epics.build_epic_with_card`, cria o épico com `status = "planning"`, `target_board_id` e aprovação automática do PRD em nome do criador (`prd_approved_at`, `prd_approved_by_id`), cria atomicamente o card controlador `type = "epic"` no `Backlog` (`agentic_execution = false`, sem `trigger_column`), emite `EPIC_UPDATED` e `CARD_UPDATED` e retorna `201 Created` (`EpicRead`).
5. Na aba **Produto** (`ProductTab`), o usuário visualiza quem aprovou o PRD e quando, pode copiar o conteúdo via `CopyMarkdownButton` ou clicar em **Editar PRD** (enquanto `status == "planning"` e não arquivado) para ajustar o texto e salvar via `PATCH /api/v1/projects/{project_id}/epics/{epic_id}`.

## 6. Fluxos Alternativos
- **FA01 - Copiar Markdown do PRD:**
  1. Quando há PRD e não está em modo edição, o botão **Copiar Markdown** copia o texto bruto de `epic.prd` sem abrir editor.
- **FA02 - Edição de título/objetivo vs PRD:**
  1. `PATCH /epics/{epic_id}` permite editar `title` e `objective` em épicos ativos, enquanto alterações em `prd` exigem estritamente `status == "planning"`.
- **FA03 - Épico com produto em revisão (`product_in_review`):**
  1. Caso a conversa de origem no Discover tenha sido reaberta (UC016), a aba **Produto** exibe o aviso `ProductReviewNotice` com link de retorno à conversa enquanto mantém o PRD aprovado vigente visível.

## 7. Fluxos de Exceção e Erros
| Código / Status | Condição | Comportamento Esperado |
|---|---|---|
| `404 board_not_found` | `board_id` informado não existe ou não pertence ao projeto | Recusa criação sem criar épico nem card. |
| `404 not_found` | Projeto ou `epic_id` inexistente | Retorna erro de não encontrado. |
| `409 epic_archived` | Tentativa de editar épico já arquivado | Recusa alteração (épicos arquivados são somente leitura). |
| `409 epic_state` | Tentativa de enviar `prd` em `PATCH` após o épico sair de `planning` | Recusa com `"O PRD só pode ser editado enquanto o épico está em planejamento"`. |
| `422 validation_error` | Título vazio ou inválido | Rejeita payload. |

## 8. Regras de Negócio
- **RN01:** Todo épico já nasce com o PRD aprovado por quem o criou diretamente (ou por quem confirmou a ideia no Discover), formando a primeira porta de governança antes do refinamento técnico.
- **RN02:** O PRD só pode ser editado manualmente enquanto o épico estiver em `planning`.
- **RN03:** O PRD deve identificar requisitos (`RF-NN`, `RNF-NN`) e histórias (`US-NN`) para que as decisões técnicas e os cards mantenham rastreabilidade.

## 9. Contratos e Referências Técnicas
- **Endpoints / Tools / Comandos / Mensagens WS:** `POST /api/v1/projects/{project_id}/epics`, `GET /api/v1/projects/{project_id}/epics`, `GET/PATCH /api/v1/projects/{project_id}/epics/{epic_id}`, MCP `create_epic`, `list_epics`, `get_epic`, WS `EPIC_UPDATED`, `CARD_UPDATED`.
- **Modelos / Tabelas Principais:** `epics`, `task_cards`.
- **Arquivos de Referência no Código:** `backend/app/api/v1/epics.py`, `backend/app/services/epics.py`, `backend/app/schemas/epic.py`, `frontend/src/pages/EpicsPage.tsx`, `frontend/src/components/epic/EpicsView.tsx`, `frontend/src/components/epic/ProductTab.tsx`, `frontend/src/components/common/CopyMarkdownButton.tsx`, `mcp-server/agentic_mcp/tools/epics.py`.
- **Specs e ADRs Relacionados:** `specs/029-epics-replace-deliveries/spec.md`, `specs/029-epics-replace-deliveries/adr-0019-epics-replace-deliveries.md`, `specs/031-copy-epic-prd-markdown/spec.md`, `docs/adr/fefb9785-D1-criacao-atomica-do-card-epico-com-board.md`.
