# Data Model: Agentes padrão de refinamento técnico e geração de cards

**Feature**: 030-default-epic-agents

**Nenhuma mudança de schema.** A feature usa as tabelas `agents` e `pipeline_steps` como estão. A migração `0018` é só de dados (research R3).

## Agente padrão de etapa (`StageDefault`, definição em código)

Definição de referência, mantida em `backend/app/services/default_agents.py`. Não fica no banco.

| Campo | Tipo | Descrição |
|---|---|---|
| `scope` | `PipelineScope` | `discover`, `technical` ou `card_generation` |
| `target` | `str` | `DISCOVER_TARGET`, `TECHNICAL_TARGET` ou `CARD_GENERATION_TARGET` |
| `agent` | `AgentCreate` | Nome, descrição, prompt, `can_write=False`, sem `command`, sem skills e modelo padrão |
| `names` | `tuple[str, str]` | `(<nome>, "<nome> (padrão)")`: nomes aceitos, em ordem de preferência |
| `is_compatible` | `(can_write, command) -> bool` | Regra da etapa (research R2) |

Instâncias:

| Etapa | Nome | Fallback | Compatível |
|---|---|---|---|
| `discover` | Discover | Discover (padrão) | sem escrita e sem comando |
| `technical` | Arquiteto técnico | Arquiteto técnico (padrão) | sem escrita e sem comando |
| `card_generation` | Gerador de cards | Gerador de cards (padrão) | sem escrita |

## Agent (existente, `agents`)

Sem colunas novas. O que a feature usa:

- `(project_id, name)` é único, e é isso que faz o fallback "(padrão)" ser necessário.
- `prompt`: quando é **exatamente igual** ao prompt da versão anterior (constante congelada na `0018`), o agente conta como "não editado" e recebe o prompt novo.
- `version`: sobe em 1 quando a `0018` troca o prompt (o controle de concorrência otimista da edição continua válido).

## PipelineStep (existente, `pipeline_steps`)

Sem colunas novas. Cada etapa de projeto (`board_id IS NULL`) tem no máximo um passo, sempre na `position = 0` (regra da feature 029).

- `agent_id` usa `ondelete=RESTRICT`: um agente ligado a uma etapa não pode ser excluído.

## Regras

### Semear a etapa (`ensure_stage_default`)

Vale na criação do projeto, na `0018` e no primeiro uso da etapa.

1. Se a etapa já tem passo, nada muda (FR-002, US2-4).
2. Para cada nome em `names`, em ordem:
   - se não existe agente com esse nome, cria o agente a partir da definição e para;
   - se existe e é compatível, reaproveita esse agente e para;
   - se existe e é incompatível, tenta o próximo nome.
3. Se nenhum nome serviu (os dois existem e são incompatíveis), a etapa fica sem agente:
   - na criação do projeto e na migração, segue sem erro;
   - no primeiro uso, a etapa falha como hoje, com `DiscoverAgentMissingError` e mensagem da etapa.
4. Cria `PipelineStep(scope, target, position=0, agent_id)`.

### Atualizar as instruções (`0018`)

- Para os agentes cujo `name` está em `names` de `technical` ou `card_generation` e cujo `prompt` é igual ao `LEGACY_PROMPT` da etapa: `prompt ← definição atual`, `version ← version + 1` e `updated_at ← now`.
- `description` também é trocada quando é igual à descrição antiga.
- Os demais campos não mudam.

## Card gerado (existente, `task_cards`)

Sem mudança. A estrutura da descrição fica no campo `description` (Markdown), conforme [contracts/agent-prompts.md](contracts/agent-prompts.md). A ordem do envelope define `position` no Backlog (`position + i`, já implementado).
