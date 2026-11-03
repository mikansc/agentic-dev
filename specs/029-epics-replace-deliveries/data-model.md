# Data Model: Épicos no lugar de Entregas

Migração `0016_epics` (depois da `0015_runner_worktrees`). Decisões em [research.md](research.md).

## Renomeações

| Antes | Depois |
|---|---|
| `deliveries` | `epics` |
| `delivery_archive_events` (`delivery_id`, `phase`) | `epic_archive_events` (`epic_id`, `status` no lugar de `phase`) |
| `delivery_deletions` (`delivery_id`) | `epic_deletions` (`epic_id`) |
| `task_cards.delivery_id` | `task_cards.epic_id` |
| `discover_ideas.delivery_id` | `discover_ideas.epic_id` |
| `DeliveryArchiveAction` | `EpicArchiveAction` |

## Removidos

- Tabelas `delivery_stage_data`, `delivery_phase_configs`.
- `pipeline_steps` com `scope = phase`; enum `PipelineScope.PHASE`.
- `deliveries.phase`; enums `StageStatus`, `JobKind.STAGE`, `UsageSource.STAGE` (registros antigos de uso migram para `epic`).
- Constantes `DEFAULT_PHASES`, `FIXED_PHASES`, `TASK_BREAKDOWN`, `EXECUTION`.

## Epic (`epics`)

| Campo | Tipo | Regra |
|---|---|---|
| id, project_id, title, objective, created_at, updated_at | — | como em `deliveries` |
| status | `EpicStatus` | ver estados |
| prd | text | obrigatório; editável enquanto `planning` |
| prd_approved_at / prd_approved_by_id | timestamptz / FK users | preenchidos ao confirmar a ideia ou criar o épico |
| technical_summary | text NULL | resumo arquitetural (ou texto legado migrado) |
| technical_revision | int, default 0 | +1 a cada rodada técnica fechada |
| approved_at / approved_by_id / approved_revision | NULL | gate do épico técnico; zerados ao enviar revisão |
| target_board_id | FK kanban_boards NULL | escolhido no "Aprovar épico" |
| feature_branch | varchar(200) NULL | `epic/<id8>-<slug>` |
| feature_pr_url | text NULL | |
| feature_pr_state | `open` \| `closed` \| `merged` NULL | |
| cards_generated_revision | int NULL | `technical_revision` da última geração de cards |
| prepare_error | text NULL | motivo de `prepare_failed` |
| completed_at | timestamptz NULL | merge do PR de feature detectado |
| archived_at, archived_by…, archive_reason, report_snapshot | — | como hoje |

Relações: `cards` (TaskCard.epic_id), `source_idea` (DiscoverIdea kind=product), `technical_conversation` (DiscoverIdea kind=technical, 0..1), `decisions`, `rounds`.

### Estados do épico

```text
planning ──Aprovar épico──▶ preparing ──ok──▶ executing ──último card concluído──▶ ready_for_merge ──PR merged──▶ completed
   ▲                           │ falha                ▲                                   │ PR closed: fica, feature_pr_state=closed
   │                           ▼                      │
   │                     prepare_failed ──tentar de novo──┘ (volta a preparing)
   └──Enviar N para revisão (de executing/ready_for_merge/prepare_failed)
```

- `preparing` inicial: ação `prepare` → `generate_cards`. Reaprovação com branch: `update_adrs` (sem cards).
- `archived_at` vale em qualquer estado (regras atuais de arquivamento).
- Épicos migrados: `executing` (cards ativos), `completed` (todos arquivados) ou `planning` (sem cards).

## DiscoverIdea (alterações)

| Campo | Tipo | Regra |
|---|---|---|
| kind | `product` \| `technical`, default `product` | listas do Discover mostram só `product` |
| epic_id | FK epics NULL | `product`: épico criado na confirmação; `technical`: único por épico (índice único parcial) |

`DiscoverTurnKind` ganha `TECH_CLOSE`. `DiscoverMessageKind` ganha `REVIEW_SCOPE` (mensagem de sistema que abre uma rodada de revisão; `payload` = itens do escopo).

## TechRound (`tech_rounds`)

| Campo | Tipo | Regra |
|---|---|---|
| id, epic_id | — | |
| kind | `initial` \| `review` | uma `initial` por épico |
| seq | int | 1, 2, … por épico |
| scope | JSON `[{key, comment}]` | vazio em `initial` |
| changed_outside_scope | JSON `[key]` | preenchido no fechamento |
| started_at, started_by_id, closed_at | — | `closed_at` NULL = rodada aberta (no máx. uma por épico) |

## TechDecision (`tech_decisions`)

| Campo | Tipo | Regra |
|---|---|---|
| id, epic_id | — | |
| key | varchar(10) | `D<n>`, único por épico, estável entre rodadas |
| position | int | ordem de exibição |
| current_version | int | |
| review_state | `approved` \| `review` | volta a `approved` ao fechar qualquer rodada |
| review_comment | text NULL | do último envio para revisão |
| changed_in_round_seq | int NULL | rodada em que foi alterada fora do escopo (selo) |
| removed_at | timestamptz NULL | agente removeu numa rodada; some da lista, fica no histórico |

## TechDecisionVersion (`tech_decision_versions`)

| Campo | Tipo | Regra |
|---|---|---|
| decision_id, version | PK composta | |
| round_id | FK tech_rounds | |
| title | varchar(200) | obrigatório |
| description | text | obrigatório |
| requirement_refs | JSON `[str]` | ≥ 1, ou `cross_cutting=true` |
| cross_cutting | bool | |
| tradeoffs | text | obrigatório |
| impacts | text | obrigatório |
| adr | text NULL | Markdown completo da ADR |
| created_at | — | |

## TaskCard (alterações)

| Campo | Tipo | Regra |
|---|---|---|
| epic_id | FK epics NULL | qualquer quadro do projeto |
| requirement_refs | JSON `[str]` default `[]` | |
| decision_keys | JSON `[str]` default `[]` | chaves `D<n>` do mesmo épico |
| pr_url | text NULL | PR do card (para a feature branch ou para a base) |
| pr_merged_at | timestamptz NULL | |

## Project (alterações)

| Campo | Tipo | Regra |
|---|---|---|
| adr_dir | varchar(200), default `docs/adr` | caminho relativo, sem `..` |

## Pipelines

`PipelineScope`: `discover`, `technical`, `card_generation` (cada um com no máximo um passo; alvos `discover`, `technical`, `card_generation`). Presets de agente: "Arquiteto técnico" e "Gerador de cards".

## Validações

- Aprovar épico exige: nenhuma rodada aberta, `revision == technical_revision`, nenhuma decisão em `review`, quadro do projeto.
- Enviar revisão exige ≥ 1 item, chaves existentes não removidas, `revision == technical_revision`, nenhum turno ativo.
- `decision_keys` de um card só aceitam chaves do épico do card.
