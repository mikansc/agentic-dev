# ADR: Agregação de agentes globais no painel de consumo (Usage)

## Contexto
Uma questão em aberto do PRD pede confirmar se `backend/app/services/usage.py` precisa de tratamento especial para agentes globais usados em múltiplos projetos. Na análise do código, `AgentKey.of(agent_id, ...)` usa `str(agent_id)` como chave de agregação. Quando `summarize()` ou `list_agent_options()` roda sem filtro `project_id`, `identity.setdefault(key, (row.agent_id, row.project_id, ...))` fixa `project_id` na primeira linha retornada pelo banco, exibindo na tabela/gráfico o consumo agregado de múltiplos projetos sob o nome de apenas um projeto arbitrário.

## Decisão
1. `UsageRecord.project_id` continua gravando o projeto da execução (nenhuma alteração na gravação ou nos filtros por projeto).
2. Em `UsageAgentRow` e `UsageAgentOption`, adicionar `is_global: bool = False` e alterar `project_id: uuid.UUID | None` e `project_name: str | None`.
3. Em `_names()`, consultar `select(Agent.id, Agent.name, Agent.project_id)` para saber se cada agente existente é global (`agent_project_id is None`).
4. Em `summarize()` e `list_agent_options()`:
   - Se `agent_id` existe e é global e `project_id` (filtro da query) é `None`: definir `row.project_id = None`, `row.project_name = None`, `is_global = True`.
   - Se filtrado por um `project_id` específico: manter `project_id` e `project_name` do projeto filtrado, marcando `is_global = True`.
   - Se o agente global já foi excluído (`agent_id is None`), o fallback `deleted:<project_id>:<name>` permanece intacto, preservando o histórico por projeto.
5. Em `frontend/src/components/usage/labels.ts`, `agentLabel` renderiza `"${name} · Global"` quando `project_name` é nulo e `is_global` é verdadeiro (e mantém `"${name} · ${project_name}"` nos demais casos).

## Consequências
- Elimina a exibição incorreta de um projeto arbitrário para agentes globais na visão geral de consumo.
- Mantém 100% de compatibilidade do parâmetro `agent` (`AgentKey`) nas URLs e endpoints de consumo.
- Filtros por projeto continuam somando apenas execuções daquele projeto.

## Alternativas
- **Dividir agentes globais por `(agent_id, project_id)` na visão geral**: descartada por alterar o contrato de `AgentKey` e dificultar enxergar o custo total de um agente global.
- **Não alterar `usage.py`**: descartada por gerar informação incorreta (nome de projeto aleatório para soma cross-project).