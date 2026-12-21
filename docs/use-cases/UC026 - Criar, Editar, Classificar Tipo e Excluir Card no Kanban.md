# UC026 - Criar, Editar, Classificar Tipo e Excluir Card no Kanban

## 1. Visão Geral
- **ID:** UC026
- **Domínio:** Quadros Kanban e Cards
- **Objetivo:** Criar cards manuais no Kanban (avulsos ou vinculados a um épico ativo) em qualquer quadro do projeto, editar seus campos enquanto aguardam no Backlog, reclassificar seu tipo (`task`, `epic`, `bug`, `study`) em qualquer coluna/status (inclusive arquivados via API/MCP) e excluí-los definitivamente quando inativos no Backlog.
- **Superfícies de Acesso:** Interface Web (`BoardPage` → `+ Novo card` / `CardFormDialog`, detalhe do card `LogViewer` → seletor **Tipo**, **Editar**, **Excluir**), API REST (`GET /api/v1/projects/{project_id}/board`, `GET /api/v1/projects/{project_id}/cards/by-key/{key}`, `POST /api/v1/projects/{project_id}/cards`, `POST /api/v1/epics/{epic_id}/cards`, `GET/PATCH/DELETE /api/v1/cards/{card_id}`), MCP (`get_kanban_board`, `get_card`, `create_card`, `update_card`, `delete_card`), WebSocket (`/ws/clients`).

## 2. Atores e Permissões
- **Ator Principal:** Usuário autenticado (membro ou administrador).
- **Atores Secundários:** Orquestrador (`trigger_column`), Browser Clients (`CARD_UPDATED`, `CARD_DELETED`), Local Runners (`WORKTREE_RELEASE` na exclusão).
- **Pré-condições de Permissão:** Qualquer usuário autenticado pode criar, editar, reclassificar e excluir cards (escopo `write` em PAT/MCP para mutações; no MCP, `delete_card` exige `confirm=true`).

## 3. Pré-condições
- Projeto e quadro de destino existem (se `board_id` omitido, usa o quadro padrão).
- Se `epic_id` for informado, o épico deve pertencer ao mesmo projeto e estar ativo (não arquivado); para cards cujo estado resultante seja `type = "epic"`, `epic_id` é obrigatório e deve apontar para um épico ativo, não `completed` e que ainda não possua outro card `type = "epic"` vinculado.
- Para edição de `title`, `description`, `epic_id` ou exclusão: card não arquivado, na coluna inicial `backlog`, sem execução em fila ou andamento (`idle`, `failed`, `cancelled`, `runner_disconnected`, `ready_for_review`).
- Para edição **isolada** de `type` (`PATCH` contendo apenas `type`): permitida em qualquer coluna e status (inclusive `running`), e também em card arquivado via REST/MCP — exceto: (a) card não arquivado cujo épico pai esteja arquivado; ou (b) conversão para `type = "epic"` em card já arquivado ou com job ativo/em fila (`ACTIVE_CARD_STATUSES` ou `waiting_clone`).

## 4. Pós-condições
- **Em caso de sucesso (criação):**
  - Número sequencial alocado atomicamente em `kanban_boards.next_card_number` gerando chave `<PREFIXO>-<N>`.
  - `TaskCard` persistido no fim de `backlog` com `type` (`task` padrão), `status = "idle"`, `agentic_execution` (padrão `true`, ou forçado para `false` quando `type = "epic"`) e `requested_by_id = NULL` (na criação manual via REST/MCP).
  - `orchestrator.trigger_column` avaliado: se Backlog tiver agentes, `agentic_execution = true` e `type != "epic"`, entra em `queued` (aguardando que um usuário dispare `retry`/`move`/`run` para definir `requested_by_id`); cards `type = "epic"` permanecem `idle`.
  - Evento `CARD_UPDATED` emitido.
- **Em caso de sucesso (edição / classificação de tipo):**
  - Campos atualizados atomicamente; edição isolada de `type` não dispara orquestração, não interrompe job nem altera coluna/fila (ao converter para `type = "epic"`, `agentic_execution` é normalizado para `false`).
  - Evento `CARD_UPDATED` emitido.
- **Em caso de sucesso (exclusão):**
  - Card, `agent_runs` e `agent_run_logs` removidos permanentemente; eventos `CARD_DELETED` e `WORKTREE_RELEASE` emitidos (sem recriação automática caso seja um card controlador `type = "epic"`).
- **Em caso de falha:**
  - Payload misto inválido (`type` + `title` fora do Backlog) é rejeitado atomicamente com `409` sem aplicar nenhum campo.

## 5. Fluxo Principal
1. No Kanban (`/projects/:id/board`), o usuário clica em **+ Novo card** (ou usa a paleta de comandos), abrindo `CardFormDialog` (que mantém rascunho local por projeto/quadro).
2. O usuário preenche **Título** (1–300 chars), escolhe **Tipo** (`Tarefa` / `task`, `Épico` / `epic`, `Bug` / `bug`, `Estudo` / `study`, padrão `Tarefa`), informa **Descrição** Markdown e seleciona **Épico** (para `task`/`bug`/`study`, padrão `Nenhum` = card avulso; para `Épico` / `type = "epic"`, a opção `Nenhum` e épicos `completed` não são aceitos, exigindo um épico ativo válido tanto na criação quanto na edição).
3. Ao salvar, o frontend envia `POST /api/v1/projects/{project_id}/cards`.
4. O backend valida schema, projeto, quadro e épico ativo, reserva o próximo número do quadro (`UPDATE ... RETURNING`), calcula `position` ao final de `backlog`, grava `TaskCard` e comita, chamando `orchestrator.trigger_column` e transmitindo `CARD_UPDATED`.
5. No card exibido na coluna (`Card.tsx`), aparece a chave (`KAN-12`), o chip categórico do tipo (`CardTypeChip`), o título e o ícone de pacote (quando vinculado a épico).
6. Ao abrir o card (`LogViewer`), o usuário pode alterar **Tipo** a qualquer momento (enviando `PATCH /api/v1/cards/{id}` apenas com `{type}`), sem afetar jobs ou coluna.
7. Enquanto o card estiver inativo em `backlog`, o usuário também pode acionar **Editar** (`PATCH /api/v1/cards/{id}` com `title`, `description`, `type`, `epic_id`) ou **Excluir** (`DELETE /api/v1/cards/{id}`).

## 6. Fluxos Alternativos
- **FA01 - Criação direta pelo atalho de Épico (`POST /api/v1/epics/{epic_id}/cards`):**
  1. Vincula automaticamente ao `epic_id` da rota e cria no Backlog do quadro informado (ou padrão).
- **FA02 - Criação com `agentic_execution = false`:**
  1. Via API ou MCP (`create_card`), criar o card com `agentic_execution = false` impede disparos automáticos no Backlog e em transições subsequentes até disparo manual (`run_card`) ou reativação da flag.
- **FA03 - Reclassificação de tipo em card arquivado via MCP/API:**
  1. Via `update_card` (com `card_id` por chave ou UUID) ou `PATCH /cards/{id}` enviando somente `{type}`, é possível reclassificar mesmo cards já arquivados na coluna final.

## 7. Fluxos de Exceção e Erros
| Código / Status | Condição | Comportamento Esperado |
|---|---|---|
| `404 card_not_found` / `board_not_found` | Card, chave, projeto ou quadro inexistente | Retorna erro de não encontrado. |
| `409 epic_archived` | Vínculo a épico arquivado, ou edição de card não arquivado cujo épico foi arquivado | Bloqueia operação mantendo imutabilidade do épico arquivado. |
| `409 epic_state` | Tentativa de criar, vincular ou reclassificar card `type = "epic"` para épico já `completed` | Bloqueia operação preservando integridade do épico concluído. |
| `409 epic_card_already_exists` | Tentativa de criar, vincular ou reclassificar um segundo card `type = "epic"` no mesmo `epic_id` | Rejeita na validação de serviço ou via fallback de `IntegrityError` em `uq_task_cards_epic_controller`. |
| `409 card_not_editable` | Edição de título/descrição/épico ou exclusão fora de `backlog`, card arquivado ou job ativo/em fila; ou reclassificação isolada para `epic` em card arquivado/ativo | Bloqueia edição/exclusão sem mutar nenhum campo (mesmo se `type` vier junto). |
| `409 repository_unlinked` | `repository_id` aponta para vínculo de repositório já desvinculado | Recusa criação ou edição com vínculo desvinculado (`backend/app/services/project_repositories.py`). |
| `422 repository_required` | Criação ou saída do tipo `epic` sem `repository_id`, sem padrão no quadro e com mais de um vínculo ativo no projeto | Retorna 422 listando os repositórios ativos disponíveis. |
| `422 issue_repository_mismatch` | URL de issue do GitHub aponta para repositório diferente do repositório do card | Recusa criação ou edição preservando o estado anterior (`backend/app/services/cards.py`). |
| `422 validation_error` | Título vazio/em branco, `type` nulo/vazio/desconhecido, campo extra no payload, `PATCH` vazio, troca de repositório de card com issue sem informar `github_issue_number` (novo ou nulo), ou tentativa de salvar `type = "epic"` sem `epic_id` válido | Rejeita com `422`. |

## 8. Regras de Negócio
- **RN01:** Os quatro tipos válidos são fixos na plataforma (`task` = `Tarefa`, `epic` = `Épico`, `bug` = `Bug`, `study` = `Estudo`); o padrão é sempre `task` (inclusive nos cards gerados automaticamente por épicos).
- **RN02:** Na criação manual via REST/MCP, `requested_by_id` nasce `NULL` (AD-137), impedindo que um card recém-criado rode silenciosamente no runner de outro colega caso o Backlog tenha agentes; o primeiro `retry`/`move`/`run` humano assume a posse de execução.
- **RN03:** Edição isolada de `type` é o único caso que dispensa o card estar no `backlog` ou ocioso (`ensure_editable`), não acionando nenhuma regra de orquestração (salvo normalização de `agentic_execution = false` e bloqueio de conversão para `epic` em card arquivado ou com execução ativa).
- **RN04:** Um épico pode ter no máximo um card `type = "epic"` vinculado (`uq_task_cards_epic_controller`), e nenhum card `type = "epic"` pode ser salvo (criado ou editado/desvinculado) sem `epic_id` válido; o desvínculo (`epic_id = null`) só é permitido quando o tipo resultante não for `epic`, e a exclusão no Backlog permanece permitida (`RF-04`).
- **RN05:** Todo card não controlador (`type != "epic"`) mira exatamente um repositório do projeto (`task_cards.repository_id` com FK sem cascata e CHECK `ck_task_cards_repository_unless_epic`). Na criação ou ao sair de `epic`, a resolução segue a ordem: informado → `kanban_boards.default_repository_id` → único vínculo ativo → `422 repository_required` (`backend/app/services/project_repositories.py`). O card controlador (`type = "epic"`) permanece com `repository_id = NULL`, sem rótulo de repositório e sem executar agentes (D7, D8).
- **RN06:** `TaskCardRead` expõe `repository` (`id`, `label`, `slug`, `unlinked`) e `issue` (`CardIssueRef`: `number`, `repository_id`, `repository_slug`, `url`) montada contra o repositório do card. Issue numérica resolve no repositório do card; URL de outro repositório retorna `422 issue_repository_mismatch`. Trocar o repositório só é permitido no Backlog e exige enviar `github_issue_number` (novo ou `null`) na mesma requisição quando já houver issue vinculada. O despacho (`orchestrator._send_card_job`) usa URL, branch base e comando de preparo do repositório do card e exige somente o clone desse repositório (D7).

## 9. Contratos e Referências Técnicas
- **Endpoints / Tools / Comandos / Mensagens WS:** `GET /api/v1/projects/{project_id}/board`, `GET /api/v1/projects/{project_id}/cards/by-key/{key}`, `POST /api/v1/projects/{project_id}/cards`, `POST /api/v1/epics/{epic_id}/cards`, `GET/PATCH/DELETE /api/v1/cards/{card_id}`, MCP `get_kanban_board`, `get_card`, `create_card`, `update_card`, `delete_card`, WS `CARD_UPDATED`, `CARD_DELETED`, `WORKTREE_RELEASE`.
- **Modelos / Tabelas Principais:** `task_cards` (`CardType`), `kanban_boards`, `agent_runs`, `agent_run_logs`.
- **Arquivos de Referência no Código:** `backend/app/api/v1/cards.py`, `backend/app/services/cards.py`, `backend/app/services/errors.py`, `backend/app/models/task_card.py`, `backend/app/schemas/task_card.py`, `backend/app/models/enums.py`, `frontend/src/components/kanban/CardFormDialog.tsx`, `frontend/src/components/kanban/Card.tsx`, `frontend/src/components/kanban/CardTypeChip.tsx`, `frontend/src/components/terminal/LogViewer.tsx`.
- **Specs e ADRs Relacionados:** `specs/014-standalone-cards/spec.md`, `specs/014-standalone-cards/adr-0010-standalone-cards.md`, `docs/adr/0e59abf6-D1-modelo-de-dados-e-migracao-do-tipo-do-ca.md`, `docs/adr/0e59abf6-D2-contrato-rest-do-tipo-e-edicao-isolada-n.md`, `docs/adr/0e59abf6-D4-contrato-mcp-de-criacao-edicao-e-leitura.md`, `docs/adr/fefb9785-D2-unicidade-do-card-epico-por-epico-e-regr.md`, `docs/adr/fefb9785-D3-bloqueio-total-de-agentes-automatico-e-m.md`.
