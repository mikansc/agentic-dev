# Research: Cards Avulsos no Kanban

**Feature**: [spec.md](spec.md) | **Plan**: [plan.md](plan.md) | **Date**: 2026-10-27

Levantamento do código atual (branch `013-settings-shell`) e decisões técnicas. Cada item: **Decision**, **Rationale**, **Alternatives considered**.

---

## R1 — `task_cards.delivery_id` passa a ser opcional

**Contexto**: `TaskCard.delivery_id` é `NOT NULL`, FK para `deliveries.id` com `ON DELETE CASCADE`, e o ORM tem `Delivery.cards` com cascade. `TaskCardRead.delivery_id` é `uuid.UUID`.

**Decision**: Migração `0008_standalone_cards` torna `task_cards.delivery_id` nullable (com `batch_alter_table`, para funcionar no SQLite dos testes). FK e `ON DELETE CASCADE` mantidos: excluir uma Entrega continua apagando os cards vinculados naquele momento (FR-008). Modelo: `Mapped[uuid.UUID | None]`; relacionamento `delivery: Mapped["Delivery | None"]`. Schema de leitura: `delivery_id: uuid.UUID | None`. Downgrade: apaga cards com `delivery_id IS NULL` (com suas execuções e logs) e volta a `NOT NULL`. A docstring do downgrade deixa claro que ele perde dados.

**Rationale**: É a mudança mínima que representa "card sem Entrega" e preserva todos os dados atuais (FR-002, SC-003). Manter o cascade preserva o comportamento atual de exclusão de Entrega.

**Alternatives considered**:
- *Entrega técnica oculta "Avulsos" por projeto*: dispensaria a migração, mas poluiria listas, relatórios, regras de fase e o congelamento de fases ("projeto com Entregas ativas"). Rejeitada na descoberta.
- *Tabela separada para cards avulsos*: duplicaria o orquestrador inteiro.

---

## R2 — Posição na coluna passa a ser por projeto

**Contexto**: `Orchestrator._next_position(session, delivery_id, column)` calcula `max(position)+1` **por Entrega e coluna**, mas o Board ordena por `(column, position)` com cards de todas as Entregas misturados. Com avulsos (`delivery_id` nulo), o filtro por Entrega deixaria de funcionar.

**Decision**: `_next_position(session, project_id, column)` passa a calcular o máximo entre os cards não arquivados do **projeto** naquela coluna. Vale para criação manual, geração pela Lista de Tarefas e `move_card`. Posições já gravadas não são renumeradas. Trocar o vínculo não muda a posição.

**Rationale**: O Board é por projeto; "fim do Backlog" (FR-003) só faz sentido nessa escala. Também corrige o empate de posições entre Entregas que já existe hoje.

**Alternatives considered**: Posição por Entrega, com "Entrega nula" como grupo próprio. Mantém o empate e complica a consulta.

---

## R3 — Regras de mutação centralizadas num serviço `cards`

**Contexto**: As regras de card estão espalhadas em `api/v1/cards.py` (`_get_card_of_active_delivery`, `ensure_active`) e no orquestrador. As novas operações (editar, (des)vincular, excluir) compartilham a mesma pré-condição (FR-005).

**Decision**: Novo `app/services/cards.py` com:
- `ensure_card_active(session, card)`: se o card tem Entrega, ela precisa estar ativa (`ensure_active`); avulso passa direto. Substitui `_get_card_of_active_delivery` nas rotas `move`, `retry`, `cancel` e `archive`, que passam a aceitar cards avulsos.
- `ensure_editable(card)`: recusa com `ConflictError` código `card_not_editable` quando o card está arquivado, fora do Backlog ou com `status in (RUNNING, QUEUED)`. A mensagem diz o motivo.
- `resolve_delivery(session, project_id, delivery_id)`: Entrega existe **e** é do mesmo projeto (senão `NotFoundError` "Delivery not found"), e está ativa (senão `DeliveryArchivedError`, que já existe).
- `create_card`, `update_card`, `delete_card`.

`ACTIVE_CARD_STATUSES = (RUNNING, QUEUED)` já existe em `delivery_archive.py` e é reutilizado.

**Rationale**: Uma única fonte das regras serve à API, ao MCP (que chama a API) e aos testes. O orquestrador fica só com transições de coluna e execução.

**Alternatives considered**: Pôr as regras direto nas rotas, como hoje. Com três novas operações e duas rotas de criação, isso duplicaria a lógica.

---

## R4 — Superfície da API

**Decision**:

| Operação | Rota | Observação |
|---|---|---|
| Criar (com ou sem Entrega) | `POST /api/v1/projects/{project_id}/cards` | corpo `{title, description, delivery_id?}` |
| Criar dentro de Entrega | `POST /api/v1/deliveries/{delivery_id}/cards` | mantida; passa a delegar ao mesmo serviço |
| Editar / (des)vincular | `PATCH /api/v1/cards/{card_id}` | campos opcionais; `delivery_id: null` explícito desvincula, ausente mantém |
| Excluir | `DELETE /api/v1/cards/{card_id}` | `204`; definitivo |
| Board | `GET /api/v1/projects/{project_id}/board` | inclui avulsos; novos filtros `standalone` e `include_archived` |

Contratos detalhados em [contracts/cards-api.md](contracts/cards-api.md).

`PATCH` segue o padrão de `projects`, `agents` e `users`. Para distinguir "ausente" de `null`, usa-se `model_fields_set` do Pydantic. Um `PATCH` sem nenhum campo é `422`.

**Rationale**: `POST /projects/{id}/cards` encaixa avulsos sem quebrar a rota existente usada pelo MCP. Os filtros no Board cobrem a consulta de avulsos arquivados (FR-021, decisão Q13) sem endpoint novo.

**Alternatives considered**:
- *`GET /projects/{id}/cards` separado para listagem*: mais "REST", mas duplicaria a consulta do Board. A semântica do Board ("cards do projeto") comporta os dois filtros.
- *`POST /cards/{id}/link` e `/unlink`*: duas rotas para o que é só um campo editável.

---

## R5 — Permissões

**Contexto**: Criar e mover cards exige apenas usuário autenticado. Tokens `read` são barrados no middleware para métodos que não são `GET/HEAD/OPTIONS` (`core/auth.py`, `READ_ONLY`). `Permission` tem só `delivery.delete`, `settings.manage` e `users.manage`.

**Decision**: Nenhuma permissão nova. `PATCH` e `DELETE` ficam automaticamente bloqueados para tokens `read` pelo middleware (FR-009, cenário US4-5).

**Rationale**: Decisão Q12 da descoberta e Assumptions da spec: mesma regra de criar e mover.

**Alternatives considered**: `Permission.CARD_DELETE` só para admin, espelhando `delivery.delete`. Rejeitada pelo usuário; fica registrado no ADR como ponto revisável quando o RBAC chegar.

---

## R6 — Exclusão definitiva

**Decision**: `delete_card`, depois de `ensure_card_active` e `ensure_editable`:
1. apaga explicitamente as linhas de `AgentRun` com `card_id`, porque o SQLite dos testes não aplica `ON DELETE CASCADE`; é o mesmo padrão de `delete_delivery`;
2. `session.delete(card)`: os `AgentRunLog` saem pelo cascade do ORM;
3. commit e broadcast de `CARD_DELETED` (R8);
4. limpa `orchestrator._log_seq` do job, se houver. Por FR-005 não há job ativo, então isso é só defensivo.

Não há registro de auditoria. Hoje a auditoria cobre só login e usuários, e a exclusão de agente também não é auditada. Fica um `logger.info` com id, projeto e usuário.

**Rationale**: FR-006. Como só cards parados no Backlog podem ser excluídos, não há job a cancelar no runner.

**Alternatives considered**: Exclusão lógica (`deleted_at`). Rejeitada na descoberta (Q15).

---

## R7 — Protocolo do runner: `JobDispatch.delivery_id` opcional

**Contexto**: `JobDispatch.delivery_id: uuid.UUID` é obrigatório. No runner, `run_card_job` não lê `delivery_id`; só `client.py:171` o usa num texto de log, e ali `task_id` tem precedência.

**Decision**: `JobDispatch.delivery_id: uuid.UUID | None = None`. O runner não muda; teste de contrato do WebSocket cobre o dispatch de card avulso com `delivery_id: null`.

**Rationale**: Mudança compatível: runners já instalados aceitam a mensagem, porque leem o dict sem validar o campo. É mudança no protocolo do runner, por isso consta no ADR (Governance).

**Alternatives considered**: Omitir o campo para avulsos. Mesmo efeito, mas `null` explícito deixa o contrato mais claro.

---

## R8 — Eventos em tempo real para o navegador

**Contexto**: `CARD_UPDATED` carrega o card inteiro. O `applyServerEvent` do frontend faz upsert nas queries `board`, `deliveryCards(card.delivery_id)` e `delivery(projectId, card.delivery_id)`. Não existe evento de exclusão de card.

**Decision**:
- Novo `CardDeletedEvent`: `{type: "CARD_DELETED", card_id, delivery_id | null}`.
- Frontend, em `CARD_UPDATED`: se `card.delivery_id` for nulo, só atualiza as queries `board`. Em todos os casos, remove o card das queries `deliveryCards`/`delivery` **de outras Entregas**, porque a troca de vínculo o tira da Entrega antiga, e invalida `deliveryReport` da Entrega antiga quando o card estava em cache.
- Frontend, em `CARD_DELETED`: remove o card de todas as queries `board`, `deliveryCards` e `delivery`; remove `cardLogs(card_id)` e `cardRuns(card_id)`; fecha o `LogViewer` se ele estiver aberto para esse card.
- Os filtros do Board (`queryKeys.board(projectId, deliveryId)`) continuam valendo. Um card avulso só aparece na query `'all'`.

**Rationale**: FR-015 e SC-004 (até 2 s, sem recarregar). Seguem o mesmo padrão de `DELIVERY_DELETED`.

**Alternatives considered**: Invalidar todas as queries de card a cada evento. É mais simples, mas refaz requisições em todos os clientes a cada mudança de status de qualquer card.

---

## R9 — Nome da Entrega no card (ícone + tooltip)

**Decision**: O `TaskCardRead` não ganha campo novo. No Board, o frontend resolve o título a partir da query de Entregas ativas do projeto (`queryKeys.deliveries(projectId)`, já usada na página de Entregas). Isso basta porque o Board só mostra cards de Entregas ativas. O `Card` mostra um ícone `Package` (lucide-react, já é dependência) com `title="Entrega: <título>"` e `aria-label` igual. Avulso não mostra ícone. Se a Entrega não estiver em cache, o tooltip mostra "Entrega" sem nome até a query carregar.

**Rationale**: Evita *join* ou *eager load* em todas as rotas e eventos que serializam card, e mantém o `CARD_UPDATED` como está. O seletor do formulário precisa da mesma lista de qualquer forma.

**Alternatives considered**: `delivery_title` no `TaskCardRead`. Exigiria carregar a relação em todo `broadcast_card`, que hoje usa só o objeto em sessão, e ficaria desatualizado ao renomear uma Entrega.

---

## R10 — UI: criação, edição e exclusão

**Decision**:
- `BoardPage` ganha um cabeçalho com o botão "+ Novo card" (ícone `Plus`), que abre `CardFormDialog` (componente novo em `components/kanban/`, sobre o `Modal` existente) no modo criação.
- `CardFormDialog` tem os campos Título (`Input`, `maxLength=300`, obrigatório, `trim` não vazio), Descrição (`textarea`) e Entrega (`select`: "Nenhuma" + Entregas ativas). Erros do servidor aparecem no próprio diálogo, que mantém o que foi digitado (FR-016). No sucesso, faz upsert no cache do Board e fecha. O evento WS cuida dos outros clientes.
- `LogViewer` (o detalhe do card) ganha "Editar" e "Excluir" quando `canEdit(card)`: `!is_archived && column === 'backlog' && !['running','queued'].includes(status)`. "Editar" abre o mesmo `CardFormDialog` no modo edição. "Excluir" abre `DeleteCardDialog`, uma confirmação simples ("Excluir definitivamente…?") sem digitar o título. Ao excluir, o detalhe fecha.
- O servidor continua sendo a fonte de verdade: um conflito `card_not_editable` aparece como erro no diálogo (US3-6).

**Rationale**: Reaproveita `Modal`, `Input`, `Button` e `ErrorText` de `styles/ui`, e o `LogViewer` já é o "detalhe do card". Diferente da exclusão de Entrega, que pede digitar o título, aqui o card está parado no Backlog e o impacto é pequeno: confirmação simples, conforme a decisão Q15.

**Alternatives considered**: Botão "+" no topo da coluna Backlog. Ocupa espaço da coluna e não funciona com o filtro por Entrega. O cabeçalho da página é o lugar das ações da tela.

---

## R11 — Board e fila consideram cards avulsos

**Contexto**: Três consultas fazem `JOIN Delivery` e exigem `Delivery.archived_at IS NULL`: `get_board`, `Orchestrator.on_runner_online` (cards `QUEUED`) e `_get_card_of_active_delivery`.

**Decision**: Trocar o `JOIN` por `OUTER JOIN` com a condição `or_(TaskCard.delivery_id.is_(None), Delivery.archived_at.is_(None))`, num helper `active_card_filter()` em `services/cards.py`, usado pelas duas consultas. A terceira vira `ensure_card_active` (R3). Com `standalone=true`, o Board aplica `delivery_id IS NULL`. Com `include_archived=true`, ignora `is_archived`, mas continua excluindo cards de Entregas arquivadas.

**Rationale**: FR-007 (fila ao voltar o runner), FR-010 e FR-021.

---

## R12 — MCP

**Decision**:
- `create_card`: sai de `deliveries.py` e vai para `kanban.py`. Assinatura: `project_id` (obrigatório) e `delivery_id` (opcional), chamando `POST /projects/{project_id}/cards`. Hoje a tool só recebe `delivery_id`. Exigir `project_id` segue o padrão das outras tools, que começam por `list_projects`. É uma mudança incompatível na assinatura, mas o MCP é versionado junto com o backend.
- Nova `update_card(card_id, title?, description?, delivery_id?, unlink: bool = False)`: `unlink=true` envia `delivery_id: null`. `unlink=true` com `delivery_id` informado é erro `validacao`. O parâmetro booleano existe porque os clientes MCP raramente distinguem "ausente" de `null`.
- Nova `delete_card(card_id, confirm: bool = False)`: sem `confirm=true`, `ToolError("validacao", …)`, no padrão de `delete_agent` e `archive_delivery`.
- `get_kanban_board` ganha `standalone` e `include_archived`.
- Descrições em português, alinhadas às demais. As instruções do servidor MCP passam a mencionar cards avulsos ("Ao avançar da Lista de Tarefas… ou crie cards avulsos com create_card").
- Testes: contrato em `tests/contract/test_tools.py` (rota e corpo de cada tool) e fluxo em `tests/integration/test_flows.py`, cobrindo criação sem Entrega, edição, vínculo e exclusão com e sem confirmação.

**Rationale**: FR-019 a FR-021 e US4.

**Alternatives considered**: Manter `create_card(delivery_id)` e criar `create_standalone_card(project_id)`. Seriam duas tools para a mesma ação, o que confunde o assistente.

---

## R13 — Constituição e ADR

**Contexto**: Princípio II diz que cards arquivados em Production "remain queryable and linked to their parent `Delivery`". Princípio III descreve Task Breakdown como "atomic task decomposition generating cards". A seção Governance exige ADR para mudança de esquema do banco e de protocolo do runner.

**Decision**:
- **ADR-0010** (`specs/014-standalone-cards/adr-0010-standalone-cards.md`) registra o vínculo opcional, a posição por projeto, o `delivery_id` opcional no `JOB_DISPATCH` e a permissão de exclusão.
- **Emenda da constituição 1.1.0 → 1.2.0** (MINOR, princípio expandido):
  - Princípio II: "…remain queryable and linked to their parent `Delivery` **when they have one**. Cards MAY be created directly on the board without a Delivery (standalone cards); they follow the same column pipelines."
  - Princípio III: Task Breakdown continua gerando cards; acrescentar que ele não é a única origem de cards.
  - A emenda é feita com `/speckit-constitution` como primeira tarefa da implementação, antes do código.

**Rationale**: Mantém a constituição como fonte de verdade (Governance) sem bloquear o plano: a violação é justificada e resolvida dentro da própria entrega (ver Complexity Tracking no plano).

---

## R14 — Testes

**Decision**:
- **Backend (pytest)**: novo `tests/test_cards.py` cobrindo: criação com e sem Entrega; Entrega de outro projeto (`404`) e arquivada (`409 delivery_archived`); título inválido (`422`); `PATCH` de título, descrição, vínculo e desvínculo; `PATCH` vazio (`422`); recusas `card_not_editable` (fora do Backlog, `running`, `queued`, arquivado); `DELETE` apagando runs e logs; Board com avulsos e filtros `standalone` e `include_archived`; card avulso disparando o pipeline da coluna e sendo executado ao voltar o runner; arquivar e excluir Entrega não afetando avulsos; token `read` barrado em `PATCH` e `DELETE`.
- `test_websocket_protocol.py`: `JOB_DISPATCH` com `delivery_id: null` e `CARD_DELETED`.
- `test_migrations.py`: `0008` torna a coluna nullable e preserva cards existentes.
- **Frontend (Vitest)**: `applyServerEvent` (troca de vínculo, `CARD_DELETED`), `Card` (ícone e tooltip), `CardFormDialog` (validação, seletor, erro do servidor), `LogViewer` (ações visíveis só quando editável), `Board`/`BoardPage` (botão "+ Novo card").
- **MCP**: R12.

**Rationale**: Constituição V e FR-022.
