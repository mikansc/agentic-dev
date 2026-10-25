# Research: Arquivamento e Exclusão de Entregas

**Feature**: [spec.md](spec.md) | **Date**: 2026-10-24

Não havia `NEEDS CLARIFICATION` no Technical Context: as quatro decisões de produto foram fechadas no `/speckit-clarify`. As decisões abaixo são de desenho, tomadas a partir do código atual (`backend/app/services/deliveries.py`, `orchestrator.py`, `api/v1/cards.py`, `core/basic_auth.py`, `frontend/src/components/delivery/`).

---

## R1. Como representar o estado de arquivamento da entrega

**Decision**: Duas partes.
- Colunas de estado em `deliveries`: `archived_at` (nulo = ativa), `archived_by`, `archive_reason`.
- Uma tabela de eventos `delivery_archive_events` (archive/unarchive), que guarda o histórico completo.

O estado atual fica na própria linha, e a lista ativa é `WHERE archived_at IS NULL`. O histórico de idas e vindas fica nos eventos (FR-022c).

**Rationale**:
- Filtrar a lista e o quadro por uma coluna indexada é trivial e barato.
- Derivar o estado do último evento exigiria subconsulta em toda listagem.
- O histórico precisa de várias linhas por entrega, porque ela pode ser arquivada e desarquivada mais de uma vez.

**Alternatives considered**:
- Só a tabela de eventos: as consultas da lista e do quadro ficam caras e propensas a erro.
- Só colunas: perde o histórico de arquivamentos anteriores ao desarquivar.
- Um enum `status` (active/archived): equivalente a `archived_at IS NULL`. Mas exige uma coluna a mais e não guarda a data, que o relatório precisa.

O nome `is_archived` já existe em `task_cards`, com outro significado (card que chegou a Production). Para não confundir, a entrega usa `archived_at`, sem booleano.

---

## R2. A "fase no momento do arquivamento" e o desarquivamento

**Decision**: A entrega não muda de `phase` ao ser arquivada. O evento `archive` guarda uma cópia (`phase`) só para o histórico. Desarquivar limpa `archived_at`, `archived_by` e `archive_reason`, e mais nada muda.

**Rationale**: Os cards, as etapas e a fase ficam intactos durante o arquivamento, porque tudo fica somente leitura. Por isso "voltar ao estado anterior" (FR-022b) é só remover a marca. Nada precisa ser restaurado.

**Alternatives considered**: Mover os cards para fora do quadro marcando `is_archived` em cada um. Foi descartado, porque se confunde com o arquivamento de Production e exigiria desfazer card a card.

---

## R3. Onde aplicar a regra "somente leitura"

**Decision**: Uma guarda única no serviço, `ensure_active(delivery)`, que lança `DeliveryArchivedError` (409, `code="delivery_archived"`). Ela é chamada no início de toda operação que altera a entrega ou os cards dela:

| Rota / operação | Arquivo |
|---|---|
| `PUT …/stages/{phase}`, `POST …/approve`, `POST …/run`, `POST …/advance` | `api/v1/deliveries.py` → `services/deliveries.py` |
| `POST /deliveries/{id}/cards` | `api/v1/cards.py` |
| `POST /cards/{id}/move`, `/retry`, `/cancel`, `/archive` | `api/v1/cards.py` (a entrega é carregada pelo `card.delivery_id`) |

No orquestrador, `on_runner_online` (que despacha cards `queued`) filtra cards de entregas arquivadas. Na prática a lista fica vazia, por causa do R4, mas o filtro protege contra corrida.

**Rationale**: A regra precisa valer "independentemente do meio usado" (FR-006). Esconder botões não basta. Uma função só, chamada nos pontos de entrada, é fácil de testar rota por rota.

**Alternatives considered**: Um middleware ou dependency do FastAPI por padrão de URL. É frágil, porque as rotas de card não têm o `delivery_id` no caminho.

**Resultados tardios do runner**: as mensagens `JOB_FINISHED` e `AGENT_RUN_FINISHED` de um job antigo já são ignoradas quando `current_job_id` não bate. Como o arquivamento exige que não haja nada ativo (R4), nenhum job da entrega está em voo no momento do arquivamento. Nenhuma mudança é necessária nos handlers.

---

## R4. O que conta como "execução ativa"

**Decision**: `has_active_work(delivery)` é verdadeiro se qualquer uma destas condições valer:
- alguma etapa está com `status = running`;
- algum card da entrega está com `status in (running, queued)`;
- algum `AgentRun` da entrega ou dos seus cards está com `status in (pending, running)`.

Com isso, arquivar ou excluir responde 409 com `code="delivery_busy"` (Q3 da clarificação).

**Rationale**: `queued` é um job esperando runner, que seria disparado sozinho quando o runner conectasse. Contá-lo como ativo evita que um card de entrega arquivada rode depois. As três fontes cobrem os dois tipos de job: fase e coluna.

**Alternatives considered**: Olhar só os `AgentRun`. Isso deixa passar o card `queued`, que ainda não tem runs criados.

---

## R5. Identidade do usuário atual

**Decision**: Uma dependency `CurrentUserDep`, que devolve `CurrentUser(username: str)`:
- Com basic auth ligada, o nome vem do cabeçalho `Authorization`, que o `BasicAuthMiddleware` já validou. O middleware passa a guardar o nome em `scope["state"]["username"]`, e o cabeçalho não é decodificado duas vezes.
- Com basic auth desligada, o nome é `settings.local_username` (padrão `"local"`).

**Rationale**: É exatamente a resposta A do Q2. Reaproveitar o middleware evita uma segunda decodificação e garante que o nome é o mesmo que passou na autenticação.

**Alternatives considered**: Decodificar o cabeçalho de novo na dependency. Funciona, mas duplica a lógica e poderia divergir se o middleware mudar.

---

## R6. Ponto único de decisão de permissões (base para RBAC)

**Decision**: Um módulo `app/core/permissions.py` com:
- `Permission(StrEnum)`: `DELIVERY_DELETE = "delivery.delete"`, `DELIVERY_UNARCHIVE = "delivery.unarchive"`.
- `permissions_for(user) -> frozenset[Permission]`: se `user.username in settings.admin_users`, devolve todas as permissões; senão, um conjunto vazio. **Esta é a única função que a RBAC futura substitui.**
- `require(permission)`, uma factory de dependency do FastAPI que lança `PermissionDeniedError` (403, `code="forbidden"`).
- `GET /api/v1/me` → `{username, is_admin, permissions: [...]}`.

`settings.admin_users: list[str] = []`, lido de `AGENTIC_ADMIN_USERS`, em JSON, como `cors_origins`. A lista vazia é o padrão seguro (FR-024).

**Rationale**:
- Rotas e frontend perguntam por *permissão*, nunca por papel (FR-025/026, SC-007).
- Trocar `permissions_for` por uma consulta a papéis não toca nenhum chamador.
- `is_admin` vai no `/me` só para exibição, e o frontend não o usa para decidir nada.

**Alternatives considered**:
- Checar `is_admin` direto nas rotas: acopla tudo ao papel e contraria SC-007.
- Uma tabela de usuários já agora: foi rejeitada no Q2 (opção C).
- Uma biblioteca de autorização (casbin, oso): dependência nova, desproporcional para duas permissões.

---

## R7. Exclusão permanente e registro de exclusão

**Decision**: `delete_delivery` faz o seguinte, em uma transação:
1. Grava `DeliveryDeletion(delivery_id, project_id, title, deleted_by, deleted_at)`, sem chave estrangeira para `deliveries`.
2. Apaga explicitamente os `AgentRun` com `delivery_id = X` ou `card_id IN (cards de X)`.
3. Apaga a entrega. O cascade do ORM remove etapas, cards e `agent_run_logs`. Os eventos de arquivamento caem por `ON DELETE CASCADE` e pelo relacionamento no ORM.

Depois do commit, faz broadcast de `DELIVERY_DELETED`.

**Rationale**:
- No PostgreSQL as FKs já têm `ON DELETE CASCADE`. Mas os testes rodam em SQLite sem `PRAGMA foreign_keys`, e `AgentRun` não é relacionamento ORM de `Delivery`.
- O delete explícito deixa o comportamento igual nos dois bancos e torna o SC-006 testável.
- O registro de exclusão não pode ter FK, senão sumiria junto.

**Alternatives considered**: Ligar `PRAGMA foreign_keys` no SQLite de teste. Seria correto, mas muda o comportamento de todos os testes existentes e esconde a dependência. Fica como melhoria separada.

---

## R8. Conteúdo e cálculo do relatório

**Decision**: Um endpoint só, `GET /projects/{pid}/deliveries/{id}/report`, monta o relatório no backend, em uma resposta. Ele serve para entregas arquivadas e também para ativas: é inofensivo e facilita os testes. A interface só o abre para arquivadas.

- **Cabeçalho**: dados da entrega mais o último evento `archive`.
- **Etapas**: as cinco fases em ordem. A fase sem `DeliveryStageData` aparece como `not_started`.
- **Resumo de execuções**: agrupado por `(scope, target)`. Para cada grupo, `total`, contagem por status (`success`, `failed`, `cancelled`, `skipped`) e `duration_seconds`, a soma de `finished_at - started_at` das runs com as duas datas.
- **Última execução**: para cada etapa e cada card, a run mais recente de cada agente. O agente é identificado por `agent_id`, ou por `agent_snapshot.name` se o agente foi apagado (FR-015).
  - "Mais recente" é o maior `started_at`, com `created_at` como desempate.
  - Runs `pending` e `skipped` não contam como "resultado".
  - Os campos são `output`, `error`, `warnings` e `skills_called`, mais o nome do agente vindo de `agent_snapshot`.
- **Cards**: `title`, `column`, `status`, `branch_name`, `commit_hash`, a data de arquivamento do card e as últimas execuções dele.

**Rationale**:
- Montar no backend evita N+1 chamadas (uma por etapa e por card) e mantém o SC-004 (menos de 3 s com 50 cards e 500 runs) com algumas consultas agregadas.
- "Por agente" segue o FR-013. Uma etapa pode ter agentes encadeados, e o último job pode ter parado no meio. Pegar só o último job mostraria agentes como `skipped`, sem o resultado que eles de fato deram.

**Alternatives considered**:
- Reutilizar `/stages/{phase}/runs` e `/cards/{id}/runs` no frontend: muitas chamadas, e o resumo ficaria no cliente.
- O resultado só do último job, em vez do último por agente: descartado pelo motivo acima.

**Saídas longas**: o backend entrega tudo. O frontend mostra cada saída recolhida acima de ~40 linhas, com "mostrar tudo". Na impressão tudo se expande (ver R10).

---

## R9. Eventos em tempo real

**Decision**:
- `DELIVERY_UPDATED` ganha `archived: bool`, o que é retrocompatível: o cliente atual ignora campos extras.
- Entra `DELIVERY_DELETED {delivery_id}`.
- O frontend, ao receber qualquer um dos dois, invalida `deliveries(projectId)`, `archivedDeliveries(projectId)`, `delivery(...)` e o board.
- Se a entrega aberta foi excluída, o frontend volta para a lista.

**Rationale**: É o canal `/ws/clients` que já existe, por projeto. O FR-008 e o SC-002 (≤ 2 s) são atendidos como as outras atualizações.

**Alternatives considered**: Um evento `DELIVERY_ARCHIVED` separado. Não é necessário: o cliente sempre refaz a consulta.

---

## R10. Interface do arquivo e do relatório

**Decision**: `DeliveriesView` ganha duas abas na coluna da esquerda: **Ativas** e **Arquivo**.
- Selecionar uma entrega arquivada mostra `DeliveryReport` no lugar de `DeliveryDetail`.
- O relatório é uma página única, sem `Board` nem `StageEditor`, com um botão "Imprimir" (`window.print()`).
- Um bloco `@media print` no Styled Components esconde o shell e a lista e expande as saídas recolhidas.
- As ações ficam em um menu no cabeçalho da entrega:
  - **Arquivar**, em `DeliveryDetail`;
  - **Desarquivar** e **Excluir**, no relatório, condicionadas ao `/me`;
  - **Excluir** também em `DeliveryDetail`, para administradores.
- Os modais reutilizam `layout/Modal.tsx`.

**Rationale**: O FR-016 pede impressão legível, e o CSS de impressão resolve sem nenhuma dependência de PDF (constituição IV). As abas mantêm o fluxo atual intacto para quem não usa o arquivo.

**Alternatives considered**:
- Uma rota separada (React Router): o app não usa roteador hoje, e adicionar um só para isso é desproporcional.
- Gerar PDF no backend: dependência nova sem ganho real sobre a impressão do navegador.
