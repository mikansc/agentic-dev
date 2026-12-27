# ADR: Rota dedicada para ajustar o título da ideia

## Contexto
O título passa a ser editável em `awaiting` e `refining`, independente do texto. O texto só pode ser editado em `awaiting` e é protegido por `context_revision`, que também protege Iniciar refinamento. O ajuste do título precisa funcionar sem Runner, agente ou acesso ao repositório e não pode acionar o agente.

## Decisão
Criar `PUT /api/v1/ideas/{idea_id}/title` com corpo `{title, expected_title}`. A resposta é `200` com `IdeaRead`. O serviço `update_idea_title` trabalha sob o lock da ideia e confere, nesta ordem: ideia de produto (`409 technical_conversation`), situação (`409 idea_not_refining` para `closed` e `discarded`), validação (`422 idea_title_invalid`), ausência de mudança (devolve a ideia sem efeito) e concorrência (`409 idea_title_changed`). Se tudo passa, grava o título, chama `touch()` e emite `DISCOVER_UPDATED`. Não altera `context_revision`, a conversa, os turnos, o rascunho de PRD nem o épico. A permissão é a das demais escritas de ideias.

## Consequências
- Iniciar refinamento e a edição do texto não são afetados por ajustes de título.
- Tela e MCP usam a mesma rota e recebem as mesmas recusas.
- A API ganha uma rota de escrita a documentar nos contratos da spec 019.

## Alternativas
- **Campo `title` opcional em `PATCH /ideas/{id}`.** Mistura regras e controles de concorrência diferentes no mesmo corpo.
- **Aumentar `context_revision` no ajuste.** Causa conflitos falsos no início e na edição do texto.

## Notas de implementação
- Rota em `backend/app/api/v1/discover.py` (`PUT /ideas/{idea_id}/title`) e serviço `update_idea_title` em `backend/app/services/discover.py`, na ordem da decisão. O corpo (`IdeaTitleUpdate`) limita cada campo a 1000 caracteres; excesso ou campo extra é `422` de formato.
- Só `title` e `updated_at` mudam; o canal do log é `web` (sessão) ou `assistant` (token pessoal), e o log nunca leva o título. Token só de leitura recebe `403`; sem login, `401`.
- Testes: `backend/tests/test_discover_api.py`, `test_rename_*` (por exemplo `test_rename_an_awaiting_idea_without_runner_agent_or_repository_access`, `test_rename_a_finished_idea_is_refused`, `test_rename_a_technical_conversation_is_refused_with_its_own_message`).
- Contrato documentado em `specs/019-product-discover-flow/contracts/discover-api.md`.
