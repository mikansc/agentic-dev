# US043 - Consultar Cards Finalizados do Projeto com Filtros e Paginação

## 1. Identificação e Enquadramento
- **ID:** US043
- **Épico / Domínio:** Quadros Kanban, Cards, Cadeias e Handoffs
- **Prioridade:** P1
- **Superfícies:** API REST (`GET /api/v1/projects/{project_id}/cards/archived`, `GET /api/v1/projects/{project_id}/cards/archived/filters`) e UI web na seção **Finalizados** (`/projects/<id>/finished`), que lista os cards arquivados do projeto em grade paginada somente leitura, oferece busca, período, épico e usuário sincronizados com a URL (`q`, `from`, `to`, `epic`, `user`) e abre o detalhe do card; as rotas não são expostas no MCP (`frontend/src/routes/AppRoutes.tsx:66`, `frontend/src/pages/FinishedPage.tsx`, `frontend/src/components/finished/FinishedFilters.tsx`, `frontend/src/hooks/useFinishedFilters.ts`, `frontend/src/components/finished/FinishedCard.tsx`, `frontend/src/components/terminal/LogViewer.tsx`).
- **Casos de Uso Relacionados:** [UC041](../use-cases/UC041%20-%20Consultar%20Cards%20Finalizados%20com%20Filtros%20e%20Paginacao.md)

## 2. História de Usuário
> **Como** usuário autenticado de um projeto,
> **Quero** consultar os cards finalizados do projeto com busca, período, filtros por épico e solicitante, paginação e opções de filtro,
> **Para que** eu encontre entregas arquivadas de qualquer quadro ou épico, incluindo cards avulsos, sem precisar de permissão administrativa.

## 3. Contexto e Motivação
- Cards arquivados só apareciam na aba de tarefas do épico; cards avulsos arquivados não tinham listagem, e `GET /projects/{id}/board` filtra um quadro, aplica `active_card_filter()` e não pagina (D2).
- A listagem precisa rodar filtros, contagem e paginação no banco, com ordem determinística `archived_at DESC, id DESC`, para manter o custo por página previsível (D2).
- Busca, período local e opções de filtro são contratos próprios do épico: mapa explícito de acentos para SQLite/Postgres (D3), endpoint separado de opções sem depender de `GET /users` (D4), dias locais inclusivos com `tz` obrigatório (D5) e índice parcial `(project_id, archived_at, id) WHERE is_archived` (D6).

## 4. Critérios de Aceitação (Dado / Quando / Então)
### CA01 - Listar apenas finalizados do projeto em todos os quadros e épicos
- **Dado** um projeto com cards arquivados e não arquivados em vários quadros, cards avulsos e cards de épicos ativos e arquivados, e outro projeto com cards arquivados,
- **Quando** o usuário chama `GET /api/v1/projects/{project_id}/cards/archived`,
- **Então** a resposta traz só cards do projeto com `is_archived = true`, de todos os quadros e estados de épico, com `items` em `TaskCardRead` contendo `epic_title` e `requested_by`, `total` e `next_offset`, e exclui não arquivados e outros projetos (`backend/tests/test_archived_cards.py:94`).

### CA02 - Buscar por título sem caixa/acento ou por chave exata
- **Dado** cards arquivados com títulos acentuados e chaves legíveis,
- **Quando** o usuário envia `q` com título em outra caixa/acentuação, com a chave exata em minúsculas, ou com `%`/`_`,
- **Então** o título casa ignorando caixa ASCII e acentos pelo mapa explícito (sem `lower()`, e letras fora do mapa só casam exatamente), a chave exata casa ignorando caixa, `%` e `_` são literais, e `q` vazio ou só com espaços não filtra (`backend/app/services/archived_cards.py:186`, `backend/tests/test_archived_cards.py:210`, `backend/tests/test_archived_cards.py:223`, `backend/tests/test_archived_cards.py:237`, `backend/tests/test_archived_cards.py:250`, `backend/tests/test_archived_cards.py:264`).

### CA03 - Filtrar período em dias locais inclusivos
- **Dado** cards arquivados em instantes UTC próximos à virada do dia local,
- **Quando** o usuário envia `from` e/ou `to` com `tz` IANA (inclusive em dia de transição de horário de verão),
- **Então** o filtro inclui o dia local inteiro em `[início de from, início do dia seguinte a to)`, aceita apenas `from` ou apenas `to`, e rejeita `422` para data/fuso inválido, `tz` ausente com data, `from > to` e datas fora do intervalo convertível para UTC (`backend/app/services/archived_cards.py:132`, `backend/app/services/archived_cards.py:156`, `backend/app/services/local_days.py:15`, `backend/tests/test_archived_cards.py:273`, `backend/tests/test_archived_cards.py:302`, `backend/tests/test_archived_cards.py:330`, `backend/tests/test_archived_cards.py:343`).

### CA04 - Filtrar por épico e solicitante, inclusive `none`
- **Dado** cards arquivados com e sem épico e com e sem solicitante,
- **Quando** o usuário envia `epic_id` e/ou `requested_by_id` com UUID ou `none`, isolados ou combinados com os demais filtros,
- **Então** os filtros são combinados em AND no SQL, `none` seleciona `IS NULL`, UUID bem formado inexistente devolve página vazia `200`, e valor malformado devolve `422` (`backend/app/services/archived_cards.py:118`, `backend/app/services/archived_cards.py:201`, `backend/tests/test_archived_cards.py:349`, `backend/tests/test_archived_cards.py:378`, `backend/tests/test_archived_cards.py:389`, `backend/tests/test_archived_cards.py:395`).

### CA05 - Paginar com total e ordem determinística
- **Dado** mais de 30 cards arquivados, inclusive com `archived_at` empatado,
- **Quando** o usuário percorre as páginas com `limit` (1–100, padrão 30) e `offset` (≥ 0),
- **Então** `total` reflete os filtros, a ordem é `archived_at DESC, id DESC`, `next_offset` aponta para a próxima página ou é `null` no fim, e não há lacunas nem duplicatas entre páginas (`backend/app/api/v1/cards.py:103`, `backend/app/services/archived_cards.py:227`, `backend/tests/test_archived_cards.py:142`, `backend/tests/test_archived_cards.py:168`, `backend/tests/test_archived_cards.py:195`).

### CA06 - Obter opções dos filtros sem cascata e sem e-mail
- **Dado** um projeto com arquivados em épicos ativos e arquivados, solicitantes distintos (com `name` ou apenas `github_login`) e cards sem solicitante,
- **Quando** o usuário chama `GET /api/v1/projects/{project_id}/cards/archived/filters`,
- **Então** recebe apenas épicos com card arquivado (ativos antes dos arquivados, ordenados por título), solicitantes distintos ordenados pelo rótulo `name` ou `github_login` sem nunca expor `email`, e `has_unrequested` conforme existência de arquivado sem solicitante; as opções não variam com filtros da listagem (`backend/app/services/archived_cards.py:260`, `backend/tests/test_archived_cards.py:441`, `backend/tests/test_archived_cards.py:475`, `backend/tests/test_archived_cards.py:515`, `backend/tests/test_archived_cards.py:531`).

### CA07 - Acesso e erros de projeto/parâmetros
- **Dado** um projeto existente ou inexistente e um usuário membro sem `users.manage`,
- **Quando** o membro chama a listagem ou as opções, ou qualquer usuário informa projeto inexistente/query inválida,
- **Então** o membro recebe `200` nas duas rotas, projeto inexistente responde `404 not_found`, e parâmetros inválidos respondem `422` (`backend/app/api/v1/cards.py:93`, `backend/app/api/v1/cards.py:126`, `backend/tests/test_archived_cards.py:425`, `backend/tests/test_archived_cards.py:430`, `backend/tests/test_archived_cards.py:537`, `backend/tests/test_archived_cards.py:542`).

### CA08 - Filtrar na UI com estado na URL
- **Dado** um projeto com cards finalizados e filtros opcionais de busca, período, épico e usuário,
- **Quando** o usuário usa a barra de filtros ou abre a URL com `q`, `from`, `to`, `epic` e `user`, inclusive junto de `card`/`board`,
- **Então** a busca é gravada e consultada após 400 ms de debounce, o período usa dias locais com `max`/`min` entre os campos e período invertido mostra **A data inicial é posterior à final** sem ir na consulta, os selects oferecem os rótulos das opções (com **(arquivado)**, **Sem épico (avulsos)**, **Sem usuário** quando `has_unrequested` e fallback **não encontrado** para UUIDs fora das opções), cada mudança grava a URL com `replace` preservando os demais parâmetros, volta à primeira página e faz uma nova consulta paginada com o total atualizado; projeto sem finalizados mostra **Nenhum card finalizado** e filtros sem resultado mostram **Nenhum card encontrado** com **Limpar filtros** (`frontend/src/hooks/useFinishedFilters.ts`, `frontend/src/components/finished/FinishedFilters.tsx`, `frontend/src/pages/FinishedPage.tsx`, `frontend/src/pages/FinishedPage.test.tsx`, `frontend/src/hooks/useFinishedFilters.test.tsx`).

## 5. Regras e Restrições de Negócio
- **RN01:** A listagem sempre parte de `project_id` + `is_archived = true`, sem o filtro de épico ativo do Kanban; inclui avulsos e cards de épicos ativos e arquivados (`backend/app/services/archived_cards.py:201`, `backend/tests/test_archived_cards.py:94`).
- **RN02:** Filtros, `count` e paginação rodam no SQL; cada página faz duas consultas (`count` e itens com `limit + 1`) e ordena por `archived_at DESC, id DESC` (`backend/app/services/archived_cards.py:227`).
- **RN03:** `limit` é 1–100 (padrão 30), `offset` ≥ 0, e `next_offset = offset + limit` somente quando há linha extra (`backend/app/api/v1/cards.py:103`, `backend/app/services/archived_cards.py:248`).
- **RN04:** O mapa de acentos e caixa ASCII é explícito e compartilhado entre SQL e Python, sem `lower()`; `%` e `_` são literais e `q` em branco não filtra (`backend/app/services/archived_cards.py:31`, `backend/app/services/archived_cards.py:186`, `backend/tests/test_archived_cards.py:223`).
- **RN05:** `from`/`to` são dias locais inclusivos no fuso `tz` (obrigatório com data) convertidos para UTC; `from > to` e datas fora do intervalo convertível são `422` (`backend/app/services/archived_cards.py:148`, `backend/app/services/archived_cards.py:156`, `backend/app/services/local_days.py:15`, `backend/tests/test_archived_cards.py:343`).
- **RN06:** `epic_id` e `requested_by_id` aceitam UUID ou o literal `none` (`IS NULL`); UUID inexistente bem formado devolve página vazia (`backend/app/services/archived_cards.py:118`, `backend/app/services/archived_cards.py:206`).
- **RN07:** As opções são sempre calculadas sobre todos os arquivados do projeto, sem cascata; `requesters` usa `name` ou `github_login` e nunca `email` (`backend/app/services/archived_cards.py:260`, `backend/tests/test_archived_cards.py:475`).
- **RN08:** O acesso acompanha as leituras de cards: qualquer usuário autenticado, sem `require(...)`/`users.manage` (`backend/app/api/v1/cards.py:93`, `backend/app/api/v1/cards.py:126`, `backend/tests/test_archived_cards.py:430`, `backend/tests/test_archived_cards.py:542`).
- **RN09:** O índice parcial `ix_task_cards_project_archived` em `(project_id, archived_at, id) WHERE is_archived` atende a listagem e a ordem sem sort adicional (`backend/app/models/task_card.py:35`, `backend/alembic/versions/0048_card_archived_index.py:26`, `backend/tests/test_migration_0048.py:20`).

## 6. Cenários de Borda e Segurança
- **CB01 - Projeto inexistente:** ambas as rotas respondem `404 not_found` (`backend/app/services/projects.py:27`, `backend/tests/test_archived_cards.py:425`, `backend/tests/test_archived_cards.py:537`).
- **CB02 - UUID inexistente bem formado:** `epic_id` ou `requested_by_id` válidos sem correspondência retornam `200` com página vazia, distinguindo-se de UUID malformado (`422`) (`backend/tests/test_archived_cards.py:378`, `backend/tests/test_archived_cards.py:389`).
- **CB03 - Sem sessão:** requisição sem credencial válida recebe `401 unauthenticated` do `AuthMiddleware` (`backend/app/core/auth.py:50`).
- **CB04 - Wildcards e acentos:** `%` e `_` em `q` são literais, e a busca casa acentos e caixa nos dois sentidos (`backend/tests/test_archived_cards.py:210`, `backend/tests/test_archived_cards.py:250`).
- **CB05 - Virada de dia e horário de verão:** os limites UTC do dia local respeitam o fuso e dias de 23/25 horas (`backend/tests/test_archived_cards.py:273`, `backend/tests/test_archived_cards.py:302`).
- **CB06 - Privacidade dos solicitantes:** `requested_by` e as opções expõem apenas `id` e `name` (nome ou login GitHub), nunca `email` (`backend/tests/test_archived_cards.py:94`, `backend/tests/test_archived_cards.py:475`).

## 7. Definição de Pronto e Evidências de Referência
- **Critérios de Verificação:** listagem paginada e filtrada no SQL com ordem determinística, busca por título/chave, período local com DST, filtros UUID/`none`, opções sem cascata e sem e-mail, acesso de membro, erros `404`/`422`, migração e modelo com o mesmo índice parcial.
- **Referências no Código:** `backend/app/api/v1/cards.py`, `backend/app/services/archived_cards.py`, `backend/app/schemas/task_card.py`, `backend/app/services/local_days.py`, `backend/app/services/cards.py`, `backend/app/models/task_card.py`, `backend/alembic/versions/0048_card_archived_index.py`, `backend/tests/test_archived_cards.py`, `backend/tests/test_migration_0048.py`, `frontend/src/routes/AppRoutes.tsx`, `frontend/src/pages/FinishedPage.tsx`, `frontend/src/components/finished/FinishedFilters.tsx`, `frontend/src/hooks/useFinishedFilters.ts`, `frontend/src/components/finished/FinishedCard.tsx`, `frontend/src/components/terminal/LogViewer.tsx`, `frontend/src/pages/FinishedPage.test.tsx`, `frontend/src/hooks/useFinishedFilters.test.tsx`.
- **Specs e ADRs Associados:** `docs/adr/1f24db16-D2-endpoint-paginado-get-projects-project-i.md`, `docs/adr/1f24db16-D3-busca-por-titulo-sem-acento-e-por-chave.md`, `docs/adr/1f24db16-D4-opcoes-dos-filtros-em-endpoint-proprio-s.md`, `docs/adr/1f24db16-D5-periodo-em-dias-locais-from-to-tz-com-li.md`, `docs/adr/1f24db16-D6-indice-parcial-project-id-archived-at-id.md`.
