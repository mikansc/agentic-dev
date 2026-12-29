# US019 - Fechar Ideia, Revisar PRD e Confirmar Criação do Épico

## 1. Identificação e Enquadramento
- **ID:** US019
- **Épico / Domínio:** Discover de Ideias e PRD
- **Prioridade:** P1
- **Superfícies:** Interface Web (`IdeaSideCard` → **Fechar ideia**, `/projects/:projectId/discover/:ideaId/review` `IdeaReviewPage` / `PrdReview`), API REST (`POST /api/v1/ideas/{idea_id}/close`, `POST /api/v1/ideas/{idea_id}/confirm`), MCP (`close_idea`, `confirm_idea`), WebSocket (`DISCOVER_DISPATCH`, `DISCOVER_FINISHED`, `DISCOVER_UPDATED`, `EPIC_UPDATED`, `CARD_UPDATED`)
- **Casos de Uso Relacionados:** [UC017](../use-cases/UC017%20-%20Fechar%20Ideia,%20Revisar%20PRD%20e%20Confirmar%20Criacao%20do%20Epico.md)

## 2. História de Usuário
> **Como** membro que concluiu o alinhamento de produto no Discover,
> **Quero** solicitar ao agente que consolide um rascunho de PRD, revisá-lo e editá-lo em Markdown antes de confirmar a criação do Épico,
> **Para que** o épico já nasça com PRD formalmente aprovado por humano (`RF-NN`, `RNF-NN`, `US-NN`) e todo o consumo prévio do Discover rastreado no custo do épico.

## 3. Contexto e Motivação
- Conforme `PRODUCT.md` e `specs/029-epics-replace-deliveries`, a confirmação do PRD é o primeiro marco explícito de governança humana antes do refinamento técnico, exigindo revisão humana final e tolerância a JSON imperfeito via normalização (`specs/034`).

## 4. Critérios de Aceitação (Dado / Quando / Então)
### CA01 - Geração de rascunho de PRD ao fechar ideia
- **Dado** uma ideia `product` em `status = "refining"`, sem turno ativo e com Runner compatível online,
- **Quando** o usuário clica em **Fechar ideia** (`POST .../close`),
- **Então** o turno `close` orienta o agente a gerar o template estruturado de PRD (`RF-NN`, `RNF-NN`, `US-NN`, escopo, decisões), recupera via `normalize_discover_envelope` se necessário, persiste `draft_title`, `draft_objective` e `draft_prd`, atualiza o cartão `prd_status` para `ready` e exibe o atalho **Revisar PRD**.

### CA02 - Revisão humana e criação atômica do Épico e card controlador
- **Dado** o rascunho salvo e aberto em `IdeaReviewPage` (`PrdReview`, com abas **Editar** e **Visualizar** e seletor **Quadro dos cards** quando `idea.epic_id === null`),
- **Quando** o usuário ajusta título, objetivo e corpo Markdown, seleciona opcionalmente o quadro Kanban (`board_id`, padrão: quadro default do projeto) e clica em **Criar épico** (`POST .../confirm`),
- **Então** o sistema fecha a ideia tornando o chat somente leitura, cria o `Epic` em `status = "planning"` com `target_board_id` preenchido usando **exatamente** os campos editados pelo humano, cria atomicamente na mesma transação o card controlador `type = "epic"` no `Backlog` (`column = "backlog"`, `status = "idle"`, `agentic_execution = false`, sem disparar `trigger_column`), registra `prd_approved_at`/`prd_approved_by_id`, vincula todos os `UsageRecord` prévios da ideia ao `epic_id`, emite `EPIC_UPDATED` + `CARD_UPDATED` + `DISCOVER_UPDATED` e navega para `/projects/:id/epics/:epicId`.

### CA03 - Reconfirmação após reabertura de produto (`product_in_review`)
- **Dado** uma ideia reaberta a partir de um épico existente (`UC016`, `idea.epic_id !== null`, sem exibir seletor de quadro na UI),
- **Quando** o novo rascunho de PRD é confirmado,
- **Então** o mesmo épico tem título, objetivo e PRD atualizados, o técnico anterior é arquivado logicamente preservando histórico, `target_board_id` e o card controlador `type = "epic"` existente são preservados (ou `target_board_id` é atualizado se `board_id` for enviado explicitamente via API/MCP, sem criar um segundo card `epic`) e o épico volta limpo para `planning` sem `product_review_at`.

## 5. Regras e Restrições de Negócio
- **RN01:** Confirmar a ideia não exige Runner online e registra formalmente quem aprovou o PRD.
- **RN02:** Enquanto não confirmar na `IdeaReviewPage`, o usuário pode clicar em **Voltar ao chat** para seguir refinando e fechar novamente mais tarde.
- **RN03:** Os custos dos turnos de Discover realizados antes da confirmação são vinculados retroativamente a `epic_id` na mesma transação.

## 6. Cenários de Borda e Segurança
- **CB01 - Confirmar antes de gerar rascunho (`409 no_draft`):** Bloqueado até que `draft_prd` exista.
- **CB02 - Chamada em conversa técnica (`409 technical_conversation`):** `close`/`confirm` do Discover recusam ideias com `kind = "technical"`.
- **CB03 - Falha no fechamento:** Mantém a ideia em `refining` para que o usuário continue o chat ou tente fechar novamente.
- **CB04 - Fallback automático no fechamento (`close`, protocolo v22):** Segue o mesmo contrato de `DISCOVER_DISPATCH` no protocolo 22, com aviso compacto em `GET /api/v1/ideas/{idea_id}/turn-fallbacks` e logs redigidos sob demanda em `GET /api/v1/ideas/{idea_id}/turns/{turn_id}/fallback-logs`.

## 7. Definição de Pronto e Evidências de Referência
- **Critérios de Verificação:** Fluxo close + fallback estruturado + edição Markdown na review + seletor **Quadro dos cards** + criação atômica do épico com card `type = "epic"` no Backlog + backfill de `usage_records.epic_id` + suporte a reabertura preservando `target_board_id` e card controlador.
- **Referências no Código:** `backend/app/api/v1/discover.py`, `backend/app/schemas/discover.py`, `backend/app/services/discover.py`, `backend/app/services/epics.py`, `backend/app/services/discover_envelope.py`, `frontend/src/pages/IdeaReviewPage.tsx`, `frontend/src/components/discover/IdeaSideCard.tsx`, `mcp-server/agentic_mcp/tools/discover.py`.
- **Specs e ADRs Associados:** `specs/019-product-discover-flow/spec.md`, `specs/029-epics-replace-deliveries/spec.md`, `specs/034-structured-output-recovery/spec.md`, `docs/adr/293c413e-D1-coluna-epic-id-em-usagerecord-com-fk-set.md`, `docs/adr/a9894e58-D6-produto-em-revisao-como-coluna-epic-prod.md`, `docs/adr/fefb9785-D1-criacao-atomica-do-card-epico-com-board.md`, `docs/adr/3d2a411e-D2-execucao-do-fallback-em-discover-e-refin.md`, `docs/adr/3d2a411e-D6-endpoints-rest-dedicados-de-fallback-e-l.md`.
