# US021 - Criar e Editar PRD de Épico Diretamente e Copiar Markdown

## 1. Identificação e Enquadramento
- **ID:** US021
- **Épico / Domínio:** Ciclo de Vida de Épicos
- **Prioridade:** P1
- **Superfícies:** Interface Web (`/projects/:projectId/epics`, `/projects/:projectId/epics/:epicId/produto`, `EpicsView` / `NewEpic`, `ProductTab`, `CopyMarkdownButton`), API REST (`POST/GET /api/v1/projects/{project_id}/epics`, `GET/PATCH /api/v1/projects/{project_id}/epics/{epic_id}`), MCP (`create_epic`, `list_epics`, `get_epic`), WebSocket (`EPIC_UPDATED`, `CARD_UPDATED`)
- **Casos de Uso Relacionados:** [UC019](../use-cases/UC019%20-%20Criar%20e%20Editar%20PRD%20de%20Epico%20Diretamente.md), [UC023](../use-cases/UC023%20-%20Consultar%20Relatorio%20e%20Arquivar%20Epico%20Permanentemente.md)

## 2. História de Usuário
> **Como** membro já com uma especificação de produto definida,
> **Quero** criar um épico diretamente com PRD aprovado, editar título, objetivo e Markdown enquanto estiver em planejamento e copiar o PRD bruto em Markdown com um clique,
> **Para que** eu pule o Discover quando já tenho requisitos claros, faça ajustes finos antes da arquitetura técnica e compartilhe o PRD facilmente com outras ferramentas.

## 3. Contexto e Motivação
- Nem todo épico precisa nascer no Discover (`specs/029-epics-replace-deliveries`); muitas especificações chegam prontas com `RF-NN`, `RNF-NN` e `US-NN`.
- Adicionalmente, usuários em andamento ou consultando arquivos precisam copiar o Markdown bruto do PRD sem entrar em modo de edição (`specs/031-copy-epic-prd-markdown`).

## 4. Critérios de Aceitação (Dado / Quando / Então)
### CA01 - Criação direta com aprovação automática de PRD e card controlador
- **Dado** um usuário em **Épicos** (`/projects/:id/epics`, formulário `NewEpic` de `EpicsView`) ou cliente MCP (`create_epic`),
- **Quando** preenche título, objetivo opcional, PRD em Markdown, escolhe opcionalmente o quadro no seletor **Quadro dos cards** (`board_id`, padrão: quadro default do projeto) e confirma **Criar épico**,
- **Então** o épico nasce com `status = "planning"`, `target_board_id`, `prd_approved_at` e `prd_approved_by_id` gravados em nome do criador, um card controlador `type = "epic"` nasce atomicamente no `Backlog` desse quadro (`status = "idle"`, `agentic_execution = false`, sem disparo de `trigger_column`), emite `EPIC_UPDATED` e `CARD_UPDATED` e abre a aba **Produto**.

### CA02 - Edição controlada do PRD em planejamento
- **Dado** um épico ativo em `status = "planning"`,
- **Quando** o usuário edita título, objetivo ou `prd` na aba **Produto** e salva (`PATCH .../epics/{epic_id}`),
- **Então** o sistema persiste as alterações e exibe quem aprovou originalmente o PRD; se `status != "planning"`, tentativas de alterar `prd` retornam `409 epic_state` (enquanto `title`/`objective` seguem editáveis em épicos ativos).

### CA03 - Cópia rápida do Markdown bruto (`CopyMarkdownButton`)
- **Dado** qualquer épico (em andamento ou arquivado no relatório) com PRD preenchido e fora do modo de edição,
- **Quando** o usuário clica em **Copiar Markdown**,
- **Então** o texto bruto de `epic.prd` é copiado para a área de transferência sem alterar o estado do épico.

## 5. Regras e Restrições de Negócio
- **RN01:** Épicos arquivados são integralmente somente leitura (`409 epic_archived`), mas mantêm habilitado o botão de copiar Markdown no relatório.
- **RN02:** Identificadores `RF-NN`, `RNF-NN` e `US-NN` no PRD servem de âncora obrigatória para rastreabilidade das decisões técnicas e dos cards gerados.

## 6. Cenários de Borda e Segurança
- **CB01 - Épico com produto em revisão (`product_in_review`):** A aba **Produto** exibe `ProductReviewNotice` com atalho para a conversa reaberta no Discover, preservando o PRD anterior visível até confirmação do novo.
- **CB02 - Título vazio ou inválido:** Rejeitado com `422 validation_error`.

## 7. Definição de Pronto e Evidências de Referência
- **Critérios de Verificação:** Criação direta REST/MCP com `board_id` opcional e criação atômica do card `type = "epic"` no Backlog, trava de edição do `prd` após `planning`, cópia Markdown em ativos e arquivados, e aviso `ProductReviewNotice`.
- **Referências no Código:** `backend/app/api/v1/epics.py`, `backend/app/schemas/epic.py`, `backend/app/services/epics.py`, `frontend/src/pages/EpicsPage.tsx`, `frontend/src/components/epic/EpicsView.tsx`, `frontend/src/components/epic/ProductTab.tsx`, `frontend/src/components/common/CopyMarkdownButton.tsx`, `mcp-server/agentic_mcp/tools/epics.py`.
- **Specs e ADRs Associados:** `specs/029-epics-replace-deliveries/spec.md`, `specs/029-epics-replace-deliveries/adr-0019-epics-replace-deliveries.md`, `specs/031-copy-epic-prd-markdown/spec.md`, `docs/adr/fefb9785-D1-criacao-atomica-do-card-epico-com-board.md`.
