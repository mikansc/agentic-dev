# UC017 - Fechar Ideia, Revisar PRD e Confirmar Criação do Épico

## 1. Visão Geral
- **ID:** UC017
- **Domínio:** Discover (Ideação e PRD)
- **Objetivo:** Solicitar ao agente de Discover a consolidação da conversa em um rascunho de PRD estruturado, permitir revisão e edição humana de título, objetivo e Markdown, e confirmar a criação do Épico (ou reconfirmação do PRD de um épico reaberto) aprovando o PRD em uma transação atômica.
- **Superfícies de Acesso:** Interface Web (`IdeaSideCard` → **Fechar ideia**, `/projects/:projectId/discover/:ideaId/review` via `IdeaReviewPage`), API REST (`POST /api/v1/ideas/{idea_id}/close`, `POST /api/v1/ideas/{idea_id}/confirm`), MCP (`close_idea`, `confirm_idea`).

## 2. Atores e Permissões
- **Ator Principal:** Usuário autenticado (membro ou administrador).
- **Atores Secundários:** Agente de Discover (no Local Runner), Serviço `structured_output` (fallback via `Instructor` + `LiteLLM`).
- **Pré-condições de Permissão:** `close` exige acesso ao repositório (`require_dispatch_access`) e runner online do solicitante; `confirm` exige usuário autenticado (escopo `write` em PAT/MCP) e não depende de runner online.

## 3. Pré-condições
- Ideia do tipo `product` em `status = "refining"` e sem turno ativo (`active_turn_id IS NULL`).
- Para `confirm`: o rascunho do PRD (`draft_prd`) deve ter sido gerado previamente pelo fechamento.

## 4. Pós-condições
- **Em caso de sucesso (`close`):**
  - Turno `close` executado no runner; envelope `prd` validado (diretamente ou via normalização estruturada do backend) e salvo em `draft_title`, `draft_objective`, `draft_prd` e `drafted_at`.
  - Mensagem de status `prd_status` atualizada para `ready`; banner **PRD gerado · Revisar PRD** exibido no chat.
- **Em caso de sucesso (`confirm`):**
  - Ideia marcada como `closed` (`closed_at`, `epic_id`) tornando o chat somente leitura.
  - Novo `Epic` criado em `status = "planning"` com `target_board_id`, `prd_approved_at` e `prd_approved_by_id` gravados, além da criação atômica do card controlador `TaskCard` (`type = "epic"`, `epic_id = epic.id`, `board_id = epic.target_board_id`, `column = "backlog"`, `status = "idle"`, `agentic_execution = false`, `title = epic.title`, `description = epic.objective`, sem disparar `trigger_column`); ou, se reabertura de produto, épico existente atualizado com preservação de `target_board_id` e do card controlador, e épico técnico anterior arquivado.
  - Todos os `UsageRecord` dos turnos prévios daquela ideia recebem `epic_id` na mesma transação.
  - Eventos `EPIC_UPDATED`, `CARD_UPDATED` (na criação do card controlador) e `DISCOVER_UPDATED` transmitidos.
- **Em caso de falha:**
  - Falha no fechamento mantém a ideia em `refining` permitindo continuar o chat ou fechar novamente; falha na confirmação mantém a ideia aberta com seu rascunho preservado.

## 5. Fluxo Principal
1. Na conversa do Discover (`IdeaChatPage`), o usuário aciona **Fechar ideia** em `IdeaSideCard`, disparando `POST /api/v1/ideas/{idea_id}/close`.
2. O backend adiciona mensagem `prd_status` (`generating`), cria `DiscoverTurn` (`kind = "close"`) com `DISCOVER_CLOSE_INSTRUCTION` (template com Problema, Objetivos, Usuários, Escopo, Fora de escopo, Requisitos `RF-NN`/`RNF-NN`/`US-NN`, Critérios de aceite, Decisões tomadas e Questões em aberto) e despacha `DISCOVER_DISPATCH`.
3. Ao receber `DISCOVER_FINISHED`, o backend extrai `PrdEnvelope`; se o parser direto falhar, tenta recuperar via `discover_envelope.normalize_discover_envelope` (`Instructor` + `LiteLLM`, marcando `turn.envelope_normalized = true`).
4. Com o rascunho salvo, o usuário clica em **Revisar PRD**, abrindo `IdeaReviewPage` (`PrdReview`, `/discover/:ideaId/review`), onde edita título, objetivo e PRD em Markdown (com aba **Editar** e **Visualizar**) e, quando `idea.epic_id === null`, escolhe opcionalmente o quadro no seletor **Quadro dos cards** (padrão: quadro default do projeto).
5. O usuário clica em **Criar épico**, enviando `POST /api/v1/ideas/{idea_id}/confirm` com `{title, objective, prd, board_id?}` revisados.
6. O backend cria o épico (com os valores revisados, não os brutos do rascunho) e, via `epics.build_epic_with_card`, resolve o quadro (`boards.resolve_board`), grava `target_board_id` e cria atomicamente o card controlador `type = "epic"` no `Backlog` (`agentic_execution = false`), marca quem aprovou o PRD, fecha a ideia, associa os registros de consumo dos turnos da ideia ao `epic_id`, comita, emite `EPIC_UPDATED`, `CARD_UPDATED` e `DISCOVER_UPDATED`, e retorna `IdeaConfirmed` (`201 Created` com `epic_id`).
7. A UI navega para a página do épico (`/projects/:id/epics/:epicId`).

## 6. Fluxos Alternativos
- **FA01 - Voltar ao chat antes de confirmar:**
  1. Na `IdeaReviewPage`, o usuário clica em **Voltar ao chat** para continuar refinando a ideia e gerar um novo fechamento depois.
- **FA02 - Reconfirmação de produto reaberto (UC016):**
  1. Quando `idea.epic_id` já está preenchido (`product_in_review = true`), `IdeaReviewPage` oculta o seletor **Quadro dos cards** e `confirm_idea` chama `_reconfirm`, atualizando título/objetivo/PRD do mesmo épico, arquivando o épico técnico anterior, limpando `product_review_at` e `approved_*`, preservando `target_board_id` (ou atualizando-o se `board_id` for enviado explicitamente via API/MCP) sem duplicar o card controlador `type = "epic"`, e retornando o épico para `planning`.
- **FA03 - Fallback automático no fechamento (`close`) (protocolo v21, épico 3d2a411e):**
  1. Turnos `close` seguem o mesmo contrato de `DISCOVER_DISPATCH` no protocolo 21: em falha elegível do modelo principal, o runner executa uma única tentativa com o modelo de fallback em sessão nova (`session_id = None`), retornando `fallback` e `primary_attempt` em `DISCOVER_FINISHED`. Os metadados do aviso compacto são lidos em `GET /api/v1/ideas/{idea_id}/turn-fallbacks` e os logs redigidos da tentativa principal em `GET /api/v1/ideas/{idea_id}/turns/{turn_id}/fallback-logs`.

## 7. Fluxos de Exceção e Erros
| Código / Status | Condição | Comportamento Esperado |
|---|---|---|
| `404 board_not_found` | `board_id` informado não existe ou pertence a outro projeto | Recusa confirmação preservando a ideia aberta. |
| `409 no_draft` | Tentativa de confirmar antes de existir `draft_prd` | Recusa confirmação orientando fechar a ideia antes. |
| `409 turn_in_progress` | Tentativa de fechar ou confirmar enquanto turno está ativo | Recusa aguardando fim do turno. |
| `409 idea_not_refining` | Ideia já fechada ou descartada | Recusa alteração. |
| `409 technical_conversation` | Tentativa de chamar `close`/`confirm` em conversa técnica | Recusa pois operação é exclusiva de ideia de produto. |
| `422 validation_error` | Título ou PRD vazios na confirmação | Rejeita valores revisados inválidos. |

## 8. Regras de Negócio
- **RN01:** Confirmar a ideia no Discover equivale à aprovação formal do PRD (`prd_approved_at` e `prd_approved_by_id`), primeira porta de governança do ciclo de épicos.
- **RN02:** O épico recebe exatamente os dados revisados pelo humano no `confirm`, jamais sobrescrevendo edições feitas na tela de revisão pelo rascunho salvo antes.
- **RN03:** O consumo de tokens/custo dos turnos do Discover ocorridos antes da criação do épico é retroativamente vinculado a `epic_id` no momento da confirmação.

## 9. Contratos e Referências Técnicas
- **Endpoints / Tools / Comandos / Mensagens WS:** `POST /api/v1/ideas/{idea_id}/close`, `POST /api/v1/ideas/{idea_id}/confirm`, MCP `close_idea`, `confirm_idea`, WS `DISCOVER_DISPATCH`, `DISCOVER_FINISHED`, `DISCOVER_UPDATED`, `EPIC_UPDATED`, `CARD_UPDATED`.
- **Modelos / Tabelas Principais:** `discover_ideas`, `discover_turns`, `epics`, `task_cards`, `usage_records`.
- **Arquivos de Referência no Código:** `backend/app/api/v1/discover.py`, `backend/app/schemas/discover.py`, `backend/app/services/discover.py`, `backend/app/services/epics.py`, `backend/app/services/discover_defaults.py`, `backend/app/services/discover_envelope.py`, `frontend/src/pages/IdeaReviewPage.tsx`, `frontend/src/components/discover/IdeaSideCard.tsx`, `mcp-server/agentic_mcp/tools/discover.py`.
- **Specs e ADRs Relacionados:** `specs/019-product-discover-flow/spec.md`, `specs/029-epics-replace-deliveries/spec.md`, `specs/034-structured-output-recovery/spec.md`, `docs/adr/293c413e-D1-coluna-epic-id-em-usagerecord-com-fk-set.md`, `docs/adr/a9894e58-D6-produto-em-revisao-como-coluna-epic-prod.md`, `docs/adr/fefb9785-D1-criacao-atomica-do-card-epico-com-board.md`, `docs/adr/3d2a411e-D2-execucao-do-fallback-em-discover-e-refin.md`, `docs/adr/3d2a411e-D6-endpoints-rest-dedicados-de-fallback-e-l.md`.
