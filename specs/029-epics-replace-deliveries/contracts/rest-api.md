# Contract: REST API e eventos WS (épicos)

Prefixo `/api/v1`. Erros no formato atual (`nao_encontrado`, `validacao`, `conflito`, …). Todas as rotas `/projects/{project_id}/deliveries/**` e `/projects/{project_id}/phases` são **removidas**.

## Épicos

| Método | Rota | Corpo | Resposta |
|---|---|---|---|
| POST | `/projects/{pid}/epics` | `{title, objective, prd}` | `EpicRead` (PRD aprovado pelo criador) |
| GET | `/projects/{pid}/epics` | — | `EpicSummary[]` ativos |
| GET | `/projects/{pid}/epics/archived` | — | `EpicSummary[]` |
| GET | `/projects/{pid}/epics/{eid}` | — | `EpicRead` |
| PATCH | `/projects/{pid}/epics/{eid}` | `{title?, objective?, prd?}` | `EpicRead`; `prd` só em `planning` |
| GET | `/projects/{pid}/epics/{eid}/report` | — | `EpicReport` (antigo `DeliveryReport`) |
| GET | `/projects/{pid}/epics/{eid}/progress` | — | `{total, done, by_column: [{board_id, column, count}]}` |
| POST | `/projects/{pid}/epics/{eid}/archive` · `/restore` · DELETE | como hoje | |

`EpicSummary`: `id, title, status, approved_at, cards_total, cards_done, feature_pr_url, feature_pr_state, archived_at`.

`EpicRead`: summary + `objective, prd, prd_approved_at/by, technical_summary, technical_revision, approved_*, target_board_id, feature_branch, cards_generated_revision, prepare_error, technical_conversation_id, open_round: TechRoundRead | null, decisions: TechDecisionRead[]`.

`TechDecisionRead`: `key, position, review_state, review_comment, changed_in_round_seq, current: TechDecisionVersionRead, previous: TechDecisionVersionRead | null, versions_count`.

## Épico técnico

| Método | Rota | Corpo | Efeito |
|---|---|---|---|
| POST | `/projects/{pid}/epics/{eid}/technical/start` | — | cria a conversa `technical` e a rodada `initial`; dispara o primeiro turno. `conflito` se já existe |
| POST | `/projects/{pid}/ideas/{conversation_id}/messages` · `/answers` · `/turns/{tid}/cancel` | como no Discover | a conversa técnica usa as mesmas rotas |
| POST | `/projects/{pid}/epics/{eid}/technical/close` | — | turno `TECH_CLOSE` da rodada aberta |
| GET | `/projects/{pid}/epics/{eid}/decisions/{key}/versions` | — | `TechDecisionVersionRead[]` |
| POST | `/projects/{pid}/epics/{eid}/technical/review` | `{revision, items: [{key, comment?}]}` (≥ 1) | abre rodada `review`, marca as decisões, invalida a aprovação, posta `REVIEW_SCOPE` e dispara o turno |
| POST | `/projects/{pid}/epics/{eid}/approve` | `{revision, board_id}` | gate do épico → `preparing` |
| POST | `/projects/{pid}/epics/{eid}/prepare/retry` | — | só em `prepare_failed` |
| POST | `/projects/{pid}/epics/{eid}/cards/generate` | — | só `executing` e `cards_generated_revision < approved_revision`; `generate_cards` com `scope=changed` |

Conflitos: `conflito/technical_changed` (revisão desatualizada), `conflito/round_open`, `conflito/turn_in_progress`, `conflito/epic_state`.

## Cards e Kanban

- `POST /projects/{pid}/boards/{bid}/cards`: `delivery_id` → `epic_id`, aceito em qualquer quadro.
- `GET /projects/{pid}/boards/{bid}` aceita `?epic_id=` (filtra cards).
- `TaskCardRead` ganha `epic_id, epic_title, requirement_refs, decision_keys, pr_url, pr_merged_at`.

## Projeto

- `PATCH /projects/{pid}`: `adr_dir`.
- `GET/PUT /projects/{pid}/pipeline`: escopos `discover`, `technical`, `card_generation` (sem `phase`).

## Discover

- `POST /projects/{pid}/ideas/{iid}/confirm` cria **épico** (`{epic_id}` na resposta, no lugar de `delivery_id`).
- `GET /projects/{pid}/ideas` retorna só `kind=product`.

## Eventos WS (frontend)

| Evento | Payload |
|---|---|
| `EPIC_UPDATED` | `EpicRead` (substitui `DELIVERY_UPDATED`) |
| `EPIC_ARCHIVED` / `EPIC_DELETED` | como hoje, renomeados |
| `IDEA_UPDATED` | inalterado (também para conversas técnicas) |
| `PHASES_UPDATED`, `STAGE_*` | removidos |
