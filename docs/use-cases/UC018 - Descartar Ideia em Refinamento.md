# UC018 - Descartar Ideia em Refinamento

## 1. Visão Geral
- **ID:** UC018
- **Domínio:** Discover (Ideação e PRD)
- **Objetivo:** Encerrar definitivamente uma ideia aguardando refinamento ou em refinamento que não será convertida em épico, tornando toda a conversa somente leitura e preservando histórico e consumo para consulta.
- **Superfícies de Acesso:** Interface Web (`IdeaSideCard` → **Descartar ideia** com confirmação), API REST (`POST /api/v1/ideas/{idea_id}/discard`), MCP (`discard_idea` com `confirm=true`).

## 2. Atores e Permissões
- **Ator Principal:** Usuário autenticado (membro ou administrador).
- **Atores Secundários:** Browser Clients (`DISCOVER_UPDATED`).
- **Pré-condições de Permissão:** Qualquer usuário autenticado (requer escopo `write` em PAT/MCP; via MCP exige `confirm=true`).

## 3. Pré-condições
- Ideia é de produto (`kind = "product"`), está em `status = "awaiting"` ou `"refining"`, não possui turno ativo (`active_turn_id IS NULL`) e não é uma reabertura de produto de um épico existente (`epic_id IS NULL`).

## 4. Pós-condições
- **Em caso de sucesso:**
  - `status` atualizado para `discarded` e `discarded_at` gravado.
  - Campo de entrada de mensagens é substituído pelo banner somente leitura `"Ideia descartada: a conversa fica disponível somente para leitura."`.
  - Evento `DISCOVER_UPDATED` transmitido ao projeto.
  - Descartada na espera (`awaiting`): `started_at` continua nulo, nenhuma mensagem nem turno existem e nenhum agente ou Runner é acionado; o texto registrado e o contexto (arquivos e links) continuam legíveis, somente para leitura (`backend/tests/test_discover_api.py::test_discard_an_awaiting_idea`).
- **Em caso de falha:**
  - Ideia permanece no status anterior (`awaiting` ou `refining`).

## 5. Fluxo Principal
1. Na página do chat da ideia (`/projects/:id/discover/:ideaId`), o usuário clica em **Descartar** no card lateral (`IdeaSideCard`) e confirma a ação irreversível. Para uma ideia aguardando, a confirmação informa que ela ainda não foi enviada ao agente.
2. O frontend envia `POST /api/v1/ideas/{idea_id}/discard`.
3. O backend aplica lock na ideia, valida que é `product`, está `awaiting` ou `refining`, não tem `epic_id` vinculado (não é reabertura) e não possui turno ativo.
4. O backend define `status = IdeaStatus.DISCARDED`, `discarded_at = utcnow()`, comita e emite `DISCOVER_UPDATED`.
5. A interface atualiza exibindo a conversa em modo somente leitura.

## 6. Fluxos Alternativos
- **FA02 - Descartar na espera, em vez de iniciar:**
  1. Numa ideia **Aguardando refinamento** (UC014), o usuário que não quer seguir com ela aciona **Descartar** em vez de **Iniciar refinamento**; o diálogo informa que a ideia ainda não foi enviada ao agente. O descarte não exige agente de Discover, Runner nem clone e vale mesmo se o contexto já foi preparado. Uma ideia descartada na espera não pode mais ser iniciada nem editada (`409 idea_not_refining`), e quem estava com a confirmação do início aberta recebe o aviso de que foi descartada (`IdeaChatPage`).
- **FA01 - Descarte via MCP (`discard_idea`):**
  1. O cliente MCP só chama o endpoint se receber explicitamente `confirm=true`, orientando o assistente a confirmar antes com o usuário por ser ação irreversível.

## 7. Fluxos de Exceção e Erros
| Código / Status | Condição | Comportamento Esperado |
|---|---|---|
| `404 not_found` | `idea_id` inexistente | Retorna erro de ideia não encontrada. |
| `409 turn_in_progress` | Existe turno em execução/aguardando clone | Recusa descarte enquanto o turno estiver ativo. |
| `409 idea_not_refining` | Ideia já foi fechada ou descartada | Recusa operação (o descarte de ideia `awaiting` é aceito). Depois do descarte, iniciar, editar, anexar e mensagens respondem `idea_not_refining`. |
| `409 epic_state` | Ideia é uma reabertura de produto de um épico (`epic_id != null`) | Recusa descarte: `"A ideia reaberta de um épico não pode ser descartada: confirme o PRD novo"`. |
| `409 technical_conversation` | Tentativa em conversa técnica de épico | Recusa operação exclusiva de ideias de produto. |

## 8. Regras de Negócio
- **RN01:** Descartar uma ideia é permanente e irreversível; o histórico da conversa permanece visível somente para leitura.
- **RN02:** Uma ideia reaberta a partir de um épico existente não pode ser descartada para não deixar o épico travado com `product_in_review`.
- **RN03:** Descartar uma ideia `awaiting` nunca chama o orquestrador: só `POST /ideas/{id}/start` aciona o agente (`backend/tests/test_discover_api.py::test_only_the_start_triggers_the_agent_and_every_other_write_never_does`).

## 9. Contratos e Referências Técnicas
- **Endpoints / Tools / Comandos / Mensagens WS:** `POST /api/v1/ideas/{idea_id}/discard`, MCP `discard_idea`, WS `DISCOVER_UPDATED`.
- **Modelos / Tabelas Principais:** `discover_ideas`.
- **Arquivos de Referência no Código:** `backend/app/api/v1/discover.py`, `backend/app/services/discover.py`, `backend/tests/test_discover_api.py`, `frontend/src/components/discover/IdeaSideCard.tsx`, `frontend/src/pages/IdeaChatPage.tsx`, `mcp-server/agentic_mcp/tools/discover.py`.
- **Specs e ADRs Relacionados:** `specs/019-product-discover-flow/spec.md`, `docs/adr/a9894e58-D6-produto-em-revisao-como-coluna-epic-prod.md`, `docs/adr/a3d8de89-D1-estagio-awaiting-e-registro-sem-disparo.md`.
