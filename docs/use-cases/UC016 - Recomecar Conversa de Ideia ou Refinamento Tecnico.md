# UC016 - Recomeçar Conversa de Ideia ou Refinamento Técnico

## 1. Visão Geral
- **ID:** UC016
- **Domínio:** Discover (Ideação e PRD)
- **Objetivo:** Permitir ao usuário retroceder uma conversa (de produto no Discover ou técnica em um Épico) até uma resposta anterior do agente, arquivando logicamente o ramo descartado, revertendo rodadas/decisões afetadas ou reabrindo o produto de um épico em planejamento, e solicitando nova resposta ao agente.
- **Superfícies de Acesso:** Interface Web (`IdeaChatPage` e `TechnicalTab`/`TechnicalChat` → `RestartDialog`), API REST (`GET /api/v1/ideas/{idea_id}/messages/{message_id}/restart-preview`, `POST /api/v1/ideas/{idea_id}/messages/{message_id}/restart`).

## 2. Atores e Permissões
- **Ator Principal:** Usuário autenticado (membro ou administrador).
- **Atores Secundários:** Épico associado (quando produto já confirmado ou conversa técnica), Local Runner, Browser Clients (`DISCOVER_UPDATED`, `EPIC_UPDATED`).
- **Pré-condições de Permissão:** Exige acesso ao repositório, agente compatível e runner online do solicitante (checados antes de qualquer mutação); token `write` via API.

## 3. Pré-condições
- A ideia já foi iniciada (UC014): uma ideia `awaiting` não tem resposta do agente e responde `409 idea_not_started`.
- A mensagem alvo pertence à conversa, tem autor `agent`, tipo `text` ou `questions` e ainda está ativa (`archived_at IS NULL`); a mensagem de sistema `context` (contexto lido) nunca é alvo.
- Não há turno em andamento na conversa (`active_turn_id IS NULL`).
- Para **ideia de produto já fechada/confirmada em um épico**: o épico deve estar ativo (não arquivado), em `status = "planning"`, sem `product_in_review` e sem turno ativo no refinamento técnico.
- Para **conversa técnica**: o épico deve estar ativo, em `status = "planning"` e com `product_in_review = false`.

## 4. Pós-condições
- **Em caso de sucesso:**
  - Registro auditável criado em `discover_restarts` com ator e impacto calculado.
  - Mensagem alvo e todas as mensagens posteriores recebem `archived_at` e `restart_id` (nunca são excluídas fisicamente).
  - `idea.agent_session_id` é zerado para que o próximo turno envie o histórico ativo limpo.
  - Se houver `draft_*` gerado após o ponto de corte, o rascunho de PRD é descartado.
  - Em ideia de produto fechada: ideia volta para `status = "refining"`, épico recebe `product_review_at` (`product_in_review = true`), mantendo o PRD aprovado atual visível até confirmação do novo PRD.
  - Em conversa técnica: rodadas fechadas desde o início da rodada da resposta e suas alterações em decisões/versões são revertidas/arquivadas, a rodada da resposta volta a ficar aberta e eventual aprovação técnica anterior é retirada.
  - A linha de contexto lido (`system`/`context`) e a primeira mensagem do usuário ficam: o corte começa na resposta do agente, e o novo turno leva o `idea_context` da ideia no despacho, já que a sessão do agente foi zerada.
  - Novo turno `chat` é disparado respondendo ao gatilho original da mensagem descartada; eventos `DISCOVER_UPDATED` e `EPIC_UPDATED` (quando houver épico) são transmitidos.
- **Em caso de falha:**
  - Nenhuma mensagem é arquivada e nenhum estado é alterado (todas as validações executam sob lock antes de qualquer gravação).

## 5. Fluxo Principal
1. Na conversa do Discover ou no chat técnico (aberto ou expandido por **Ver conversa**), o usuário aciona a opção **Recomeçar daqui** em uma resposta do agente.
2. O frontend abre `RestartDialog`, que consulta `GET /api/v1/ideas/{idea_id}/messages/{message_id}/restart-preview`.
3. O backend valida elegibilidade e calcula `RestartPreview`: quantidade de mensagens que serão arquivadas (`messages_count`), se um rascunho de PRD será descartado (`draft_discarded`), se reabre produto do épico (`reopens_product`) e quais rodadas/decisões técnicas serão revertidas (`rounds_reverted`, `decisions_reverted`).
4. O usuário revisa o impacto exato e confirma clicando em **Recomeçar**, disparando `POST /api/v1/ideas/{idea_id}/messages/{message_id}/restart`.
5. Sob lock na ideia/épico, o backend revalida todas as pré-condições e prontidão do runner/agente (`check_discover_ready`), localiza a mensagem gatilho anterior (`_restart_trigger`), cria o registro em `discover_restarts`, marca `archived_at`/`restart_id` nas mensagens a partir do corte, limpa `agent_session_id` e aplica os efeitos específicos de rascunho/produto/técnico.
6. O backend cria e comita o novo `DiscoverTurn` (`CHAT`), despacha `DISCOVER_DISPATCH` com o histórico ativo atualizado ao runner e emite `DISCOVER_UPDATED` (e `EPIC_UPDATED`, se aplicável).

## 6. Fluxos Alternativos
- **FA01 - Recomeço em conversa técnica sobre mensagem de sistema:**
  1. Se a resposta descartada respondia à abertura da conversa ou ao escopo de revisão (`REVIEW_SCOPE`), o novo turno utiliza exatamente essa mensagem de sistema como gatilho.
- **FA02 - Cancelamento no diálogo de confirmação:**
  1. Se o usuário fechar `RestartDialog` sem confirmar, nenhuma chamada de escrita ocorre.

## 7. Fluxos de Exceção e Erros
| Código / Status | Condição | Comportamento Esperado |
|---|---|---|
| `404 not_found` | Ideia, mensagem ou épico inexistente | Informa recurso não encontrado. |
| `409 turn_in_progress` | Turno em andamento na ideia ou no refinamento técnico do épico | Recusa recomeço até conclusão/cancelamento do turno. |
| `409 epic_state` / `epic_archived` / `product_in_review` | Épico arquivado, fora de `planning` ou já com produto em revisão | Bloqueia reabertura/recomeço preservando estado. |
| `409 runner_offline` | Sem runner online do usuário para gerar a nova resposta | Recusa recomeço antes de arquivar mensagens. |
| `409 runner_outdated` | A ideia tem contexto e nenhum Runner do usuário fala o protocolo 18 (ou o projeto tem mais de um repositório e nenhum fala o 16) | Recusa recomeço antes de arquivar mensagens (`check_discover_ready`). |
| `409 discover_agent_missing` | Projeto sem agente de Discover | Recusa recomeço antes de arquivar mensagens. |
| `409 idea_not_started` / `idea_not_refining` | Ideia ainda `awaiting`, ou descartada | Recusa o preview e o recomeço; nada é arquivado. |
| `422 message_not_restartable` | Mensagem do usuário, de erro ou de sistema (inclusive a de contexto), já arquivada ou não pertencente à ideia | Rejeita solicitação de recomeço. |

## 8. Regras de Negócio
- **RN01:** Mensagens e rodadas revertidas são sempre arquivadas logicamente (`archived_at`), nunca apagadas fisicamente, preservando turnos e registros de consumo (`usage_records`).
- **RN02:** Enquanto `product_in_review = true` em um épico, o PRD anteriormente aprovado continua visível na aba Produto, mas ações técnicas (iniciar, enviar mensagem, fechar, revisar, aprovar) e o arquivamento do épico permanecem bloqueados até a confirmação do novo PRD.
- **RN04:** O recomeço passa pela mesma prontidão de qualquer turno (agente, Runner online e protocolo) e é recusado inteiro, sem arquivar nada, quando ela falha; o `idea_context` volta ao agente no turno novo (`backend/tests/test_discover_orchestration.py::test_restart_from_the_first_reply_keeps_the_context_message`).
- **RN03:** Ao confirmar o novo PRD de um produto reaberto (`UC017`), o épico técnico anterior é arquivado logicamente (preservando unicidade parcial de rodadas e decisões ativas) para iniciar novo refinamento técnico.

## 9. Contratos e Referências Técnicas
- **Endpoints / Tools / Comandos / Mensagens WS:** `GET /api/v1/ideas/{idea_id}/messages/{message_id}/restart-preview`, `POST /api/v1/ideas/{idea_id}/messages/{message_id}/restart`, WS `DISCOVER_UPDATED`, `EPIC_UPDATED`, `DISCOVER_DISPATCH`.
- **Modelos / Tabelas Principais:** `discover_restarts`, `discover_messages`, `discover_ideas`, `epics`, `tech_rounds`, `tech_decisions`.
- **Arquivos de Referência no Código:** `backend/app/api/v1/discover.py`, `backend/app/services/discover.py`, `backend/app/services/epic_technical.py`, `backend/app/models/discover_restart.py`, `frontend/src/components/discover/RestartDialog.tsx`, `frontend/src/pages/IdeaChatPage.tsx`, `frontend/src/components/epic/TechnicalTab.tsx`, `backend/tests/test_discover_orchestration.py`.
- **Specs e ADRs Relacionados:** `docs/adr/a9894e58-D1-arquivamento-logico-por-archived-at-rest.md`, `docs/adr/a9894e58-D3-historico-enviado-ao-runner-tambem-em-se.md`, `docs/adr/a9894e58-D6-produto-em-revisao-como-coluna-epic-prod.md`, `docs/adr/a9894e58-D8-arquivar-o-tecnico-preservando-a-unicida.md`, `docs/adr/a3d8de89-D8-contexto-entregue-ao-agente-pelo-campo-i.md`, `docs/adr/a3d8de89-D9-mensagem-discreta-de-contexto-lido-como.md`.
