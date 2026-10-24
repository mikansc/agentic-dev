# Data Model: Catálogo de Agentes

**Feature**: [spec.md](spec.md) | **Research**: [research.md](research.md)

Todas as tabelas novas usam os mixins existentes `UUIDPrimaryKey` e `Timestamps`, e os enums são guardados com `str_enum`. Os campos JSON usam `JSONType`.

## Agent (`agents`) — novo

| Campo | Tipo | Regras |
|---|---|---|
| `id` | UUID | PK |
| `project_id` | UUID FK → `projects.id` | `ondelete=CASCADE`, index |
| `name` | String(200) | obrigatório, sem espaços nas pontas, `UNIQUE(project_id, name)` |
| `description` | Text | padrão `""` |
| `model` | String(200) \| null | |
| `prompt` | Text | obrigatório, mínimo 1 caractere sem espaço |
| `skills` | JSON `list[str]` | sem duplicatas, cada item com 1–200 caracteres |
| `command` | Text \| null | opção avançada (substitui o comando padrão do runner) |
| `can_write` | Boolean | padrão `false` (FR-002) |
| `version` | Integer | começa em 1 e sobe a cada PATCH que muda campo de execução (`model`, `prompt`, `skills`, `command`, `can_write`) |

Relações: `project.agents` (cascade delete) e `agent.steps` (sem cascade, porque a FK do passo usa RESTRICT).

## PipelineStep (`pipeline_steps`) — novo

| Campo | Tipo | Regras |
|---|---|---|
| `id` | UUID | PK |
| `project_id` | UUID FK → `projects.id` | `ondelete=CASCADE`, index |
| `scope` | enum `PipelineScope` (`phase`, `column`) | |
| `target` | String(40) | um valor de `DeliveryPhase` se `scope=phase`, ou de `KanbanColumn` se `scope=column` (validado no schema) |
| `position` | Integer | 0..n-1, contínuo, `UNIQUE(project_id, scope, target, position)` |
| `agent_id` | UUID FK → `agents.id` | `ondelete=RESTRICT`, index |
| `chain_previous` | Boolean | padrão `false`, e obrigatoriamente `false` em `position=0` |

Um mesmo agente pode aparecer em vários passos, inclusive no mesmo pipeline (edge case). Salvar um pipeline substitui todos os passos daquele `(scope, target)` numa única transação.

## ColumnConfig (`column_configs`) — alterado

- Remove `agents`.
- Mantém `auto_advance` e `UNIQUE(project_id, column)`.

## StageConfig (`stage_configs`) — removido

Sem `agents`, a tabela não tem mais conteúdo. Os passos de fase passam a viver em `pipeline_steps` com `scope=phase`.

## AgentRun (`agent_runs`) — novo

| Campo | Tipo | Regras |
|---|---|---|
| `id` | UUID | PK |
| `project_id` | UUID FK → `projects.id` | `CASCADE`, index |
| `job_id` | UUID | index; agrupa os passos de um mesmo dispatch |
| `card_id` | UUID FK → `task_cards.id` \| null | `CASCADE`, index; preenchido em job de coluna |
| `delivery_id` | UUID FK → `deliveries.id` \| null | `CASCADE`, index; preenchido em job de fase |
| `scope` / `target` | `PipelineScope` / String(40) | fase ou coluna em que rodou |
| `step_index` | Integer | posição do passo no pipeline despachado |
| `agent_id` | UUID FK → `agents.id` \| null | `ondelete=SET NULL`, para o histórico sobreviver à exclusão do agente |
| `agent_snapshot` | JSON | `{name, model, prompt, skills, command, can_write, version}` como despachado |
| `chained_input` | Text \| null | resposta do passo anterior recebida, já truncada |
| `output` | Text | resposta final, padrão `""` |
| `skills_called` | JSON `list[str]` | em ordem de chamada, com repetições |
| `warnings` | JSON `list[{code, detail}]` | códigos: `write_attempt`, `chain_input_truncated` |
| `status` | enum `AgentRunStatus` | ver transições abaixo |
| `error` | Text \| null | |
| `started_at` / `finished_at` | DateTime(tz) \| null | |

Exatamente um entre `card_id` e `delivery_id` é não nulo (`CHECK`).

### Transições de `AgentRunStatus`

```text
pending ──AGENT_RUN_STARTED──▶ running ──AGENT_RUN_FINISHED──▶ success | failed | cancelled
pending ──(passo anterior falhou / job cancelado)──▶ skipped
running ──(runner desconectado / servidor reiniciado)──▶ failed (error="runner_disconnected")
```

O backend cria uma linha `pending` para cada passo no momento do dispatch. Assim, a UI já mostra todo o pipeline enquanto ele roda.

## Enums novos (`app/models/enums.py`)

- `PipelineScope`: `phase`, `column`.
- `AgentRunStatus`: `pending`, `running`, `success`, `failed`, `cancelled`, `skipped`.

## Regras de validação (schemas Pydantic)

- `AgentCreate` / `AgentUpdate`: `extra="forbid"`. Nome e prompt passam por strip e não podem ficar vazios. Skills sem duplicatas.
- Conflito de nome → 409 `{"detail": "Agent name already in use"}` (US1 cenário 3).
- `PipelineStepWrite`: `agent_id` precisa pertencer ao projeto, senão 422 com o índice do passo (FR-010). `chain_previous=true` em `position=0` → 422.
- `DELETE /agents/{id}` com passos referenciando o agente → 409 com a lista `usages: [{scope, target, position}]` (FR-004).

## Mapeamento migração → modelo novo

Ver [research.md](research.md) R9. Os dados antigos `{"name", "model", "prompt", "skills", "command"}` viram uma linha em `agents` (deduplicada), e cada ocorrência vira uma linha em `pipeline_steps`.
