# UC041 - Consultar Cards Finalizados com Filtros e Paginação

## 1. Visão Geral
- **ID:** UC041
- **Domínio:** Quadros Kanban e Cards
- **Objetivo:** Consultar os cards finalizados (`is_archived = true`) de um projeto em todos os seus quadros e épicos, com busca por título ou chave, período em dias locais, filtros por épico e solicitante, contagem total e paginação determinística, além de obter as opções de filtro calculadas apenas sobre os arquivados do projeto.
- **Superfícies de Acesso:** API REST (`GET /api/v1/projects/{project_id}/cards/archived`, `GET /api/v1/projects/{project_id}/cards/archived/filters`). Não há UI neste branch e as rotas não são expostas no MCP.

## 2. Atores e Permissões
- **Ator Principal:** Usuário autenticado (membro ou administrador) com acesso de leitura aos cards do projeto.
- **Atores Secundários:** Banco de dados (`task_cards`, `kanban_boards`, `epics`, `users`), `ZoneInfo` para converter dias locais em UTC.
- **Pré-condições de Permissão:** O acesso é o mesmo das leituras de cards; as rotas não usam `require(...)` nem exigem `users.manage`, então um membro comum pode listar e obter as opções (`backend/app/api/v1/cards.py:93`, `backend/app/api/v1/cards.py:126`, comprovado por `backend/tests/test_archived_cards.py:400` e `backend/tests/test_archived_cards.py:512`). Sem sessão válida, o `AuthMiddleware` responde `401 unauthenticated` (`backend/app/core/auth.py:50`).

## 3. Pré-condições
- O projeto identificado por `project_id` existe; caso contrário a rota responde `404 not_found` (`backend/app/services/projects.py:27`, chamado em `backend/app/api/v1/cards.py:112` e `backend/app/api/v1/cards.py:134`).
- O projeto pode não ter nenhum card arquivado: a listagem devolve página vazia e as opções devolvem listas vazias com `has_unrequested = false`.

## 4. Pós-condições
- **Em caso de sucesso (listagem):** resposta `200` com `ArchivedCardPage { items: TaskCardRead[], total: int, next_offset: int | null }` (`backend/app/schemas/task_card.py:186`). Os itens são apenas cards do projeto com `is_archived = true`, de todos os quadros, incluindo avulsos e cards de épicos ativos e arquivados; cards não arquivados e de outros projetos ficam de fora (`backend/app/services/archived_cards.py:180`, `backend/tests/test_archived_cards.py:94`). Cada `TaskCardRead` traz `epic_title` e `requested_by` carregados (`backend/app/schemas/task_card.py:129`, `backend/app/services/archived_cards.py:216`).
- **Em caso de sucesso (opções):** resposta `200` com `ArchivedCardFilters { epics: [{id, title, archived}], requesters: [{id, name}], has_unrequested: bool }` (`backend/app/schemas/task_card.py:170`, `backend/app/schemas/task_card.py:178`). `epics` contém apenas épicos com card arquivado no projeto, ativos antes dos arquivados e ordenados por título; `requesters` contém usuários distintos com card arquivado, ordenados pelo rótulo (`name`, senão `github_login`, nunca `email`); `has_unrequested` indica existência de card arquivado sem `requested_by_id` (`backend/app/services/archived_cards.py:239`).
- **Em caso de falha:** as duas rotas são somente leitura, sem escrita persistida; parâmetros inválidos respondem `422` e projeto inexistente responde `404` (`backend/app/services/archived_cards.py:112`, `backend/app/services/archived_cards.py:142`).

## 5. Fluxo Principal
1. O cliente envia `GET /api/v1/projects/{project_id}/cards/archived` com os filtros opcionais `q`, `from`, `to`, `tz`, `epic_id`, `requested_by_id`, `limit` (1–100, padrão 30) e `offset` (≥ 0) (`backend/app/api/v1/cards.py:93`).
2. O backend confirma que o projeto existe (`backend/app/api/v1/cards.py:112`) e valida os parâmetros: `epic_id`/`requested_by_id` aceitam UUID ou o literal `none`; `tz` precisa ser um fuso IANA válido e obrigatório quando há `from` ou `to`; `from` não pode ser posterior a `to` (`backend/app/services/archived_cards.py:126`).
3. O serviço monta as condições no SQL: `project_id` + `is_archived = true`, filtros de épico/solicitante (UUID ou `IS NULL` para `none`), busca `q` e período local (`backend/app/services/archived_cards.py:180`).
4. `q` sem conteúdo após `strip()` não filtra; caso contrário, casa o título ignorando caixa e acentos por um mapa explícito compartilhado entre SQL e Python, com `%` e `_` escapados como literais, ou a chave exata do card ignorando maiúsculas/minúsculas (`backend/app/services/archived_cards.py:165`, `backend/app/services/cards.py:37`, `backend/tests/test_archived_cards.py:210`, `backend/tests/test_archived_cards.py:223`, `backend/tests/test_archived_cards.py:236`, `backend/tests/test_archived_cards.py:250`).
5. `from`/`to` são dias locais inclusivos em `tz`, convertidos para UTC com `ZoneInfo` e DST (`backend/app/services/local_days.py:15`, `backend/app/services/archived_cards.py:195`); qualquer um dos limites pode ser omitido (`backend/tests/test_archived_cards.py:259`, `backend/tests/test_archived_cards.py:288`).
6. O backend executa o `count` com as mesmas condições e busca a página com `ORDER BY archived_at DESC, id DESC`, `OFFSET` e `LIMIT limit + 1`; `next_offset` é `offset + limit` quando há mais linhas e `null` na última página (`backend/app/services/archived_cards.py:206`, `backend/tests/test_archived_cards.py:142`, `backend/tests/test_archived_cards.py:168`).
7. Para as opções, o cliente envia `GET /api/v1/projects/{project_id}/cards/archived/filters`; o backend consulta épicos e usuários com `EXISTS` em cards arquivados do projeto, verifica `requested_by_id IS NULL` e devolve as opções sem cascata (`backend/app/api/v1/cards.py:126`, `backend/app/services/archived_cards.py:239`, `backend/tests/test_archived_cards.py:411`, `backend/tests/test_archived_cards.py:445`, `backend/tests/test_archived_cards.py:485`).

## 6. Fluxos Alternativos
- **FA01 - Combinação de filtros:** `q`, período, `epic_id` e `requested_by_id` são aplicados em conjunto (AND) na mesma consulta; a combinação também entra no `total` (`backend/app/services/archived_cards.py:180`, `backend/tests/test_archived_cards.py:365`).
- **FA02 - UUID inexistente bem formado:** filtros `epic_id` ou `requested_by_id` com UUID válido sem correspondência devolvem `200` com `items: []`, `total: 0` e `next_offset: null`, não `404` (`backend/tests/test_archived_cards.py:348`).
- **FA03 - Projeto sem arquivados:** a listagem devolve página vazia e as opções devolvem `{"epics": [], "requesters": [], "has_unrequested": false}` (`backend/tests/test_archived_cards.py:501`).
- **FA04 - Empate de `archived_at`:** a ordenação desempata por `id DESC`, sem lacunas ou duplicatas entre páginas (`backend/app/services/archived_cards.py:218`, `backend/tests/test_archived_cards.py:168`).
- **FA05 - Opções sem cascata:** as opções são sempre calculadas sobre todos os arquivados do projeto, independentemente dos filtros aplicados na listagem (`backend/app/services/archived_cards.py:244`).

## 7. Fluxos de Exceção e Erros
| Código / Status | Condição | Comportamento Esperado |
|---|---|---|
| `401 unauthenticated` | Requisição sem sessão ou credencial válida | Recusada pelo `AuthMiddleware` (`backend/app/core/auth.py:50`). |
| `404 not_found` | `project_id` inexistente em qualquer uma das duas rotas | Retorna `Project not found` (`backend/app/services/projects.py:27`, `backend/tests/test_archived_cards.py:395`, `backend/tests/test_archived_cards.py:507`). |
| `422 validation_error` | `epic_id`/`requested_by_id` fora do formato UUID/`none`, `tz` inválido, `from`/`to` sem `tz` ou `from > to` | Retorna os erros por campo de query e não executa a consulta (`backend/app/services/archived_cards.py:112`, `backend/app/services/archived_cards.py:142`, `backend/tests/test_archived_cards.py:316`, `backend/tests/test_archived_cards.py:359`). |
| `422` (validação de query/path) | `limit` fora de 1–100, `offset < 0`, data malformada em `from`/`to` ou `project_id` que não é UUID | Rejeitado na borda FastAPI antes do serviço (`backend/app/api/v1/cards.py:103`, `backend/tests/test_archived_cards.py:195`, `backend/tests/test_archived_cards.py:316`). |

## 8. Regras de Negócio
- **RN01:** A consulta base é sempre `project_id` do path + `is_archived = true`, sem o filtro de épico ativo do Kanban; por isso inclui cards de épicos arquivados e cards avulsos de todos os quadros (`backend/app/services/archived_cards.py:180`, `backend/tests/test_archived_cards.py:94`).
- **RN02:** A ordem é sempre `archived_at DESC, id DESC`, com filtros, contagem e paginação no banco; cada página usa duas consultas (`count` e itens com `limit + 1`) (`backend/app/services/archived_cards.py:206`).
- **RN03:** `limit` é 1–100 com padrão 30 e `offset` é ≥ 0; `next_offset = offset + limit` quando existe linha extra, senão `null` (`backend/app/api/v1/cards.py:103`, `backend/app/services/archived_cards.py:227`).
- **RN04:** A busca por título é insensível a caixa e acentos por um mapa explícito usado no SQL e no Python (SQLite não tem `unaccent` e `lower()` só cobre ASCII), casando também a chave exata ignorando caixa; `%` e `_` são literais e `q` em branco não filtra (`backend/app/services/archived_cards.py:29`, `backend/app/services/archived_cards.py:165`, `backend/tests/test_archived_cards.py:210`, `backend/tests/test_archived_cards.py:223`, `backend/tests/test_archived_cards.py:236`).
- **RN05:** `from` e `to` são dias locais inclusivos no fuso IANA `tz`, convertidos para limites UTC semiabertos (`>= início de from`, `< início do dia seguinte a to`); `tz` é obrigatório quando há data e `from > to` é inválido (`backend/app/services/archived_cards.py:142`, `backend/app/services/local_days.py:15`, `backend/tests/test_archived_cards.py:259`).
- **RN06:** `epic_id` e `requested_by_id` aceitam UUID ou `none`; `none` vira `IS NULL`, UUID inexistente devolve página vazia e valor malformado é `422` (`backend/app/services/archived_cards.py:112`, `backend/app/services/archived_cards.py:185`, `backend/tests/test_archived_cards.py:322`, `backend/tests/test_archived_cards.py:348`).
- **RN07:** As opções de filtro só listam épicos e solicitantes que possuem card arquivado no projeto, sem cascata; épicos ativos vêm antes dos arquivados e ordenados por título, e solicitantes são distintos e ordenados pelo rótulo `name` ou `github_login`, nunca `email` (`backend/app/services/archived_cards.py:239`, `backend/tests/test_archived_cards.py:411`, `backend/tests/test_archived_cards.py:445`).
- **RN08:** O índice parcial `ix_task_cards_project_archived` em `(project_id, archived_at, id) WHERE is_archived` atende listagem e ordenação sem passo extra de sort (`backend/app/models/task_card.py:35`, `backend/alembic/versions/0048_card_archived_index.py:26`, `backend/tests/test_migration_0048.py:20`).

## 9. Contratos e Referências Técnicas
- **Endpoints / Tools / Comandos / Mensagens WS:** `GET /api/v1/projects/{project_id}/cards/archived`, `GET /api/v1/projects/{project_id}/cards/archived/filters`. Sem tool MCP e sem UI neste branch.
- **Modelos / Tabelas Principais:** `task_cards` (índice parcial `ix_task_cards_project_archived`), `kanban_boards`, `epics`, `users`. Respostas: `ArchivedCardPage`, `TaskCardRead`, `RequestedByRead`, `ArchivedCardFilters`, `ArchivedEpicOption`.
- **Arquivos de Referência no Código:** `backend/app/api/v1/cards.py`, `backend/app/services/archived_cards.py`, `backend/app/schemas/task_card.py`, `backend/app/services/local_days.py`, `backend/app/services/cards.py`, `backend/app/models/task_card.py`, `backend/alembic/versions/0048_card_archived_index.py`, `backend/tests/test_archived_cards.py`, `backend/tests/test_migration_0048.py`.
- **Specs e ADRs Relacionados:** `docs/adr/1f24db16-D2-endpoint-paginado-get-projects-project-i.md`, `docs/adr/1f24db16-D3-busca-por-titulo-sem-acento-e-por-chave.md`, `docs/adr/1f24db16-D4-opcoes-dos-filtros-em-endpoint-proprio-s.md`, `docs/adr/1f24db16-D5-periodo-em-dias-locais-from-to-tz-com-li.md`, `docs/adr/1f24db16-D6-indice-parcial-project-id-archived-at-id.md`.
