# Research: Múltiplos quadros Kanban e Propriedades do projeto

**Feature**: [spec.md](spec.md) | **Date**: 2026-10-29

Cada item registra a **decisão**, o **porquê** e as **alternativas** descartadas. Ao fim do Phase 0, nenhum `NEEDS CLARIFICATION` ficou pendente.

---

## R1 — Esquema de quadros e colunas

**Decision**: duas tabelas novas.

- `kanban_boards`: `project_id`, `prefix`, `name`, `description`, `is_default`, `next_card_number` e `columns_version`.
- `board_columns`: `board_id`, `key`, `name`, `description`, `position`, `role`, `auto_advance` e `removed_at`.

`board_columns` substitui `column_configs`, que é removida pela migração. Detalhes em [data-model.md](data-model.md).

**Rationale**: o auto-avanço é um atributo da coluna, e manter `column_configs` só para ele duplicaria a identidade da coluna. O modelo espelha `delivery_phases` (chave imutável, nome, posição), que já tem o padrão de autosave e de UI que a spec pede para reutilizar.

**Alternatives considered**:

- Manter `column_configs` e adicionar `board_id`: são duas tabelas para a mesma entidade.
- Colunas como JSON dentro do quadro: impede FK e unicidade, e complica as consultas de "cards ativos na coluna".

## R2 — Chave da coluna deixa de ser enum

**Decision**: as chaves de coluna passam a ser `VARCHAR(40)` em todas as referências. Hoje são `str_enum(KanbanColumn)`, com tamanho 32. `KanbanColumn` sai do modelo; no lugar entra a constante `DEFAULT_COLUMNS`, com as tuplas `(key, name)` das 6 colunas padrão. Ela é usada pelo seed, pela cópia em quadros novos e pela configuração global. Colunas criadas pelo usuário recebem `c_<secrets.token_hex(4)>`, como as fases (`p_<hex>` em `delivery_phases.py`).

**Rationale**: o `str_enum` já grava VARCHAR sem tipo nativo no PG, então a mudança de tipo é barata. As 6 chaves padrão se mantêm, então dados, logs e o mapa global continuam válidos sem reescrita.

**Alternatives considered**: slug do nome (descartado na descoberta) e UUID da coluna em todas as referências (migração maior, e logs e MCP ficam ilegíveis).

## R3 — Colunas fixas: inicial e final

**Decision**: `board_columns.role` é `initial`, `final` ou `free`. Todo quadro tem exatamente uma `initial` (posição 0) e uma `final` (última posição). As regras que hoje comparam com `BACKLOG` ou `PRODUCTION` passam a comparar o papel da coluna:

- edição e exclusão de card só no Backlog (`cards.ensure_editable`) usam `role == initial`;
- arquivamento manual (`api/v1/cards.archive_card`) e o arquivamento automático (`orchestrator` linhas 178 e 582) usam `role == final`;
- cards novos, de `create_card` e da ida à Execução, nascem na coluna `initial`.

Nos quadros migrados e copiados, a coluna `initial` tem a chave `backlog` e a `final` tem `production`.

**Rationale**: a regra da descoberta (Q34) torna a coluna final explícita. Usar o papel em vez da chave mantém a regra mesmo quando a coluna é renomeada.

**Alternatives considered**: "a última por posição" (reordenar mudaria o que arquiva) e uma flag livre por coluna (mais de uma coluna final, regra ambígua para o auto-avanço).

## R4 — Referências de coluna passam a carregar o quadro

**Decision**: `board_id` é adicionado como:

- `task_cards.board_id`: NOT NULL, FK com CASCADE;
- `pipeline_steps.board_id`: nullable, obrigatório quando `scope = column` (CHECK), FK com CASCADE;
- `agent_runs.board_id`: nullable, preenchido nas execuções de card, FK com SET NULL;
- `agent_run_logs.board_id`: NOT NULL, FK com CASCADE (os logs morrem com o card).

`get_steps(project, COLUMN, key)` passa a ser `get_column_steps(board_id, key)`. `PipelineStep.target` continua sendo a chave.

**Rationale**: decisão Q23 (quadro + chave). Muda pouco o código atual, que já guarda `target: String(40)`.

**Alternatives considered**: FK para `board_columns.id` (descartada na descoberta).

## R5 — Numeração `PREFIXO-N`

**Decision**: `task_cards.number` é INT NOT NULL, com UNIQUE `(board_id, number)`. Na criação de um card, `allocate_card_number(board)` faz um `SELECT … FOR UPDATE` na linha do quadro, lê e incrementa `next_card_number` na mesma transação da inserção. Na criação em lote (ida à Execução), o incremento é de N de uma vez. A chave é derivada (`f"{board.prefix}-{card.number}"`), não é armazenada e vai como `key` em `TaskCardRead`.

**Rationale**: o lock de linha garante unicidade e números que nunca são reutilizados (FR-018). Como o prefixo é imutável, guardar a chave seria redundante.

**Alternatives considered**: `MAX(number)+1` (reutiliza o número após uma exclusão e tem corrida) e sequência do PG por quadro (não é portátil para o SQLite dos testes).

## R6 — Exatamente um quadro padrão

**Decision**: um índice único parcial `uq_kanban_boards_default` em `(project_id) WHERE is_default`, suportado por PG e SQLite. `set_default(board)` desmarca o padrão atual e marca o novo na mesma transação, com lock da linha do projeto. A UI pede confirmação antes. A exclusão rejeita `is_default` com `409 board_is_default`.

**Rationale**: a invariante fica no banco, não só no serviço.

## R7 — Prefixo: validação e sugestão

**Decision**:

- **Validação**: regex `^[A-Z]{2,10}$` depois de `upper()`, único no projeto (UNIQUE `(project_id, prefix)`). Erros vão para o campo: `prefix_invalid` e `prefix_taken`.
- **Sugestão**: é calculada no cliente para o modal e no servidor para a migração e para projetos novos, com o mesmo algoritmo, coberto por testes de mesma tabela:
  1. Normaliza para ASCII (remove acentos), separa palavras por caracteres que não são letras e usa a inicial de cada palavra.
  2. Se der menos de 2 letras, usa as primeiras letras do nome contínuo (ex.: "Speckit" → SP).
  3. Corta em 10 letras.
  4. Se colidir, acrescenta letras do nome e depois letras do alfabeto (A, B…) até ficar único. O comprimento máximo continua 10.
  5. Se não houver nenhuma letra, usa `KB`, e o passo 4 resolve colisões.

  Exemplos: agentic-dev → AD; "Speckit flow" → SF.

**Rationale**: é previsível e fácil de testar, e o usuário pode editar no modal.

## R8 — Ação embutida `ensure_pull_request`

**Decision**: `COLUMN_ACTIONS` passa a ser indexado pela chave da coluna (`{"review": ["ensure_pull_request"]}`). Qualquer quadro que tenha a coluna de chave `review` (o migrado e as cópias) mantém o comportamento. Colunas criadas pelo usuário (`c_…`) não têm ações embutidas.

**Rationale**: preserva o comportamento atual sem um conceito novo. Configurar ações embutidas por coluna fica fora do escopo e é candidato a uma feature própria.

**Alternatives considered**: um toggle "garantir PR" por coluna, que é útil para quadros speckit, mas aumenta o escopo e não foi pedido.

## R9 — Autosave e concorrência das colunas

**Decision**: o padrão de `delivery_phases` é reutilizado:

- `GET /boards/{id}/columns` devolve `columns_version`;
- `PUT /boards/{id}/columns` substitui a lista ordenada (adições, renomes, descrições, ordem, auto-avanço) com o `columns_version` esperado. Se divergir, responde `409 columns_changed` e o cliente recarrega e reaplica;
- os agentes de cada coluna são salvos por `PUT /boards/{id}/pipeline`, com o mesmo formato de passos do pipeline de fases.

No frontend, o hook `usePhaseAutosave` é generalizado. A fila de intents e o reducer passam a valer para "itens ordenados com passos", e `useBoardColumnsAutosave` usa esse núcleo. `PhaseCardRow` e `PhaseFormModal` passam a receber os rótulos e as regras por props, com o toggle de auto-avanço como um extra opcional.

As regras diferem das fases: não há trava por entregas ativas; a remoção é bloqueada só quando há cards ativos na coluna (`409 column_has_cards`, com `active_cards`); e as fixas são `initial` e `final`, não as duas últimas.

**Rationale**: a spec pede a mesma implementação de Fases da entrega (FR-032), e o versionamento já resolve as edições concorrentes.

## R10 — Remoção de coluna com cards arquivados

**Decision**: a remoção de uma coluna `free` é lógica: marca `removed_at`, sai das listas e das validações e libera a posição. Os passos de pipeline da coluna são apagados. Os cards arquivados que apontam para ela continuam exibindo o nome guardado na linha removida. A chave nunca é reutilizada, porque colunas novas recebem um `c_<hex>` aleatório. A exclusão do quadro apaga tudo em cascata.

**Rationale**: atende ao "último nome conhecido" da spec sem precisar de um snapshot por card.

**Alternatives considered**: remoção física, que deixaria o arquivado só com a chave.

## R11 — Resolução de quadro e card no MCP

**Decision**:

- **API REST**:
  - `GET /projects/{id}/boards` lista os quadros.
  - Os endpoints por quadro usam `board_id` (UUID).
  - `GET /projects/{id}/boards/by-prefix/{prefix}` resolve um prefixo.
  - `GET /projects/{id}/cards/by-key/{key}` resolve uma chave `PREFIXO-N` (404 se não existir).
- **MCP**, que é um cliente REST separado:
  - O helper `resolve_board(project_id, board_id)` aceita um UUID, que é usado direto, ou um prefixo, resolvido por `by-prefix`.
  - O helper `resolve_card(card_id, project_id)` aceita um UUID, usado direto, ou uma chave, que exige `project_id` e é resolvida por `by-key`. Ele é aplicado em todas as tools com `card_id`.
  - O parâmetro `ColumnParam` deixa de ser um `Literal` e vira `str`. A validação passa a ser do servidor (`422`/`validacao` para coluna fora do quadro).
  - `move_card` não muda o formato.

**Rationale**: a API continua tipada por UUID, e o atalho legível fica na borda (MCP e rotas de UI).

## R12 — Rotas da área Propriedades

**Decision**:

- A seção `pipelines` sai de `Section` e de `PROJECT_ITEMS`. `settings` passa a ter sub-rotas:
  - `/projects/:id/settings` (Geral)
  - `/settings/usage`
  - `/settings/pipelines/:tab?` (`phases` padrão e `discover`)
  - `/settings/boards`
  - `/settings/boards/:prefix`
- O `AppShell` mostra `ProjectSettingsSidebar` quando `section === 'settings'`. Ela reutiliza `Sidebar` com os itens Voltar ao dashboard (`projectPath(id)`), Geral, Consumo, Pipelines e Quadros Kanban, como `SettingsSidebar` já faz para a conta.
- `/projects/:id/pipelines` some e cai no `*` → board atual.
- `PipelinesPage` vira o conteúdo de `/settings/pipelines`, sem a aba `columns`. `PipelineSettings` perde o modo `columns`.

**Rationale**: decisões Q9 e US3. Não há redirects (FR-033). `/pipelines` cair no board é o comportamento genérico atual para seções desconhecidas.

## R13 — Quadro do Kanban na query string

**Decision**: `BoardPage` lê `useSearchParams().get('board')`:

- Sem a query, usa o padrão (`boards.find(isDefault)`).
- Com um prefixo que não existe, faz `setSearchParams({}, { replace: true })` e mostra o aviso não-modal "Quadro não encontrado; exibindo o padrão".
- O seletor faz `navigate` com push. Selecionar o padrão remove a query.
- `switchProjectPath` já reconstrói a URL sem a query, o que atende o FR-025. Um teste cobre isso.
- O prefixo é comparado após `upper()`, para tolerar `?board=spec`.

## R14 — Modal da ida à Execução

**Decision**: um endpoint novo, `GET /projects/{pid}/deliveries/{id}/execution-preview`, devolve `{board: {id, prefix, name}, card_count}`. O `card_count` vem do mesmo `parse_tasks` usado em `advance_delivery`. O `StageEditor`, quando a fase atual é `task_breakdown`, busca o preview ao clicar em avançar, abre o `Modal` com o texto da spec e só então chama `advanceDelivery`. `advance_delivery` passa a incluir `execution_board {id, prefix, name}` na resposta quando a entrega entra em Execução, e a tool do MCP repassa esse campo.

**Rationale**: o número de cards depende da lista aprovada, e o servidor é a fonte do parse. O endpoint é idempotente e leve.

**Alternatives considered**: contar no cliente com uma cópia do parser (duplica a regra).

## R15 — Protocolo do runner

**Decision**: em `JOB_DISPATCH`, `column` passa de `KanbanColumn` para `str` (a chave). Entram os campos opcionais `column_name` e `board_name`, com o mesmo padrão de `phase_name` (ADR-0005). O runner usa `column_name or column` no texto do prompt e do resumo. O formato JSON continua compatível: as chaves padrão não mudam e os campos novos são opcionais.

**Rationale**: colunas `c_<hex>` são ilegíveis no prompt do agente. Seguir o precedente de `phase_name` evita quebrar runners antigos.

## R16 — Eventos em tempo real

**Decision**:

- Um evento novo, `BOARDS_UPDATED {project_id}`, é emitido ao criar, renomear, tornar padrão, excluir ou alterar colunas. O frontend invalida `boards` e `board(id)`.
- Os eventos de card já existentes passam a carregar `board_id`, `number` e `key` em `TaskCardRead`. O `Board` ignora cards de outro quadro.
- `AgentsChanged` continua sendo emitido ao salvar o pipeline de colunas.

## R17 — Configuração global de auto-avanço

**Decision**: o formato de `new_project_auto_advance` (`{chave_padrão: bool}`, sem `production`) não muda. O serviço `create_board` aplica o mapa às colunas copiadas pela chave, tanto no quadro padrão de um projeto novo (FR-044) quanto em quadros novos (FR-004).

## R18 — Relatório da entrega e usos de agentes

**Decision**:

- `delivery_report` resolve os nomes de coluna com `(board_id, key)`, incluindo colunas removidas pelo nome guardado (R10). O ranking de colunas usa a posição dentro do quadro.
- `agents.usages_for` passa a retornar, para usos de coluna, `board_name`, `board_prefix` e `column_name`. A UI de agentes mostra "Quadro · Coluna".
- Os snapshots de relatórios de entregas já arquivadas (ADR-0005) não mudam.

## R19 — Migração `0013_kanban_boards`

**Decision**: em uma revisão Alembic, com `batch_alter_table` para compatibilidade com SQLite:

1. Cria `kanban_boards` e `board_columns`.
2. Para cada projeto:
   - cria o quadro `"Kanban - " + project.name` (cortado em 60 caracteres), com prefixo pelo algoritmo de R7 (cópia congelada na migração) e `is_default = true`;
   - cria as 6 colunas com `auto_advance` vindo de `column_configs` (a ausência vale `false`), com `role` `initial` em backlog, `final` em production e `free` nas demais.
3. Adiciona `board_id` e `number` (nullable) em `task_cards`. Preenche `board_id` com o quadro padrão do projeto e `number` com `ROW_NUMBER() OVER (PARTITION BY project_id ORDER BY created_at, id)`. Em seguida, `next_card_number = max + 1`. Torna as duas colunas NOT NULL e cria UNIQUE `(board_id, number)`.
4. Preenche `pipeline_steps.board_id` onde `scope = 'column'`, `agent_runs.board_id` nas execuções de card e `agent_run_logs.board_id` via card.
5. Altera o tipo de `task_cards.column` e `agent_run_logs.column` para VARCHAR(40).
6. Remove `column_configs`.

O `downgrade` recria `column_configs` a partir do quadro padrão e descarta os quadros extras. Ele perde dados, e isso fica documentado no ADR.

**Rationale**: uma única revisão mantém a invariante "todo card tem quadro" desde o primeiro boot. `ROW_NUMBER` existe em PG e SQLite (≥ 3.25).

**Atenção**: a feature 025 (runner worktree jobs) está em andamento e pode criar a revisão `0013`. Quem entrar por último renumera a sua.

## R20 — Emenda da constituição (Princípio II)

**Decision**: a constituição passa para a versão 1.4.0 (MINOR), com o Princípio II reescrito assim:

> - Each project has one or more Kanban boards; exactly one is the default. Each board has its own ordered columns, which act as reactive triggers.
> - Every board has two fixed columns: the initial column (`Backlog` by default) and the final column (`Production` by default). They MAY be renamed but MUST NOT be removed or moved. Other columns MAY be added, renamed, reordered and removed (a column with active cards cannot be removed).
> - Transitioning a card into a column dispatches that board column's assigned AI agents and skills to the active Local Runner.
> - Every column supports an `auto_advance` boolean toggle: [inalterado, "next column" = próxima por posição no mesmo quadro].
> - Cards reaching the final column are archived as today. Cards generated by a Delivery are created on the project's default board.
> - Cards MAY be created directly on any board without a Delivery (standalone cards); cards linked to a Delivery live only on the default board.

A emenda é aplicada no início da implementação, junto com o ADR-0016.

## R21 — Permissões

**Decision**: a edição de pipelines não exige nenhuma permissão hoje (qualquer usuário autenticado). `Permission` só tem `delivery.delete`, `settings.manage` e `users.manage`. Os endpoints de quadros e colunas seguem a mesma regra (FR-007), sem permissão nova.
