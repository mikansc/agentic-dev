# ADR: Modelo Agent com project_id anulável e índices únicos parciais

## Contexto
Atualmente `Agent.project_id` em `backend/app/models/agent.py` é obrigatório (`NOT NULL`, `ON DELETE CASCADE`) com `UniqueConstraint("project_id", "name")`. O PRD exige agentes globais independentes do ciclo de vida de qualquer projeto (`RF-01`), unicidade de nome entre globais, unicidade de `(project_id, name)` entre locais, permissão de coexistência entre um local e um global de mesmo nome (`RF-02`) e preservação integral de `AgentRun`, `UsageRecord` e `Agent.snapshot()` (`RNF-02`). Em SQL padrão (tanto PostgreSQL quanto SQLite), uma constraint `UNIQUE(project_id, name)` trata `NULL` como distinto de `NULL`, o que não impediria dois agentes globais com o mesmo nome.

## Decisão
Manter uma única tabela `agents` tornando `project_id` anulável (`NULL` = global), expondo `@property def is_global(self) -> bool: return self.project_id is None`, e substituir `uq_agents_project_id` por dois índices únicos parciais declarados com `postgresql_where` e `sqlite_where` (mesmo padrão de `PipelineStep`):
- `uq_agents_global_name` sobre `(name)` com `WHERE project_id IS NULL`;
- `uq_agents_project_name` sobre `(project_id, name)` com `WHERE project_id IS NOT NULL`.

A migração `0038_global_agents.py` aplica as alterações com `op.batch_alter_table("agents")`. A FK `ondelete="CASCADE"` em `project_id` permanece, pois só remove linhas onde `project_id` coincide com o projeto excluído; agentes globais (`project_id IS NULL`) sobrevivem. Em `Project.agents`, garante-se que a promoção de um agente (`project_id = None`) não acione `delete-orphan` em sessões com `Project.agents` carregado.

## Consequências
- `PipelineStep.agent_id` (`ON DELETE RESTRICT`), `AgentRun.agent_id` (`ON DELETE SET NULL`) e `UsageRecord.agent_id` (`ON DELETE SET NULL`) continuam referenciando uma única chave primária `agents.id`, sem mudança de schema nessas tabelas.
- A unicidade global e por projeto é garantida atomicamente pelo banco em PostgreSQL e SQLite, evitando race conditions.
- O downgrade da migração `0038` precisa rejeitar ou tratar explicitamente linhas com `project_id IS NULL` antes de restaurar `NOT NULL`.

## Alternativas
- **Tabela `global_agents` separada**: descartada por quebrar FKs diretas em `pipeline_steps`, `agent_runs` e `usage_records` e duplicar CRUD/serviços.
- **Coluna booleana `is_global` persistida + `CHECK`**: descartada por redundância com `project_id IS NULL` e risco de estado inconsistente.
- **`UNIQUE NULLS NOT DISTINCT` (PostgreSQL 15+)**: descartada por incompatibilidade com SQLite usado na suíte de testes.