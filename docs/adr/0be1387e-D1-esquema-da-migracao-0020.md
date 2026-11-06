# ADR: Esquema da migração 0020 (chamadas, passos, triagem e retry)

## Contexto
A D1 decide estender `usage_records` e criar a tabela de passos; a D6 pede o vínculo explícito de reexecução; a D8 agrega candidatos em SQL; a D9 guarda só a decisão atual da triagem. Os cards seguintes só gravam e leem, então todo o esquema entra de uma vez.

## Decisão
Uma única migração `0020` (`down_revision` `0019`), sem backfill, que cria:

- `usage_records`: `stage_kind`, `stage_key`, `stage_label`, `output_chars`, `output_kind`, `tool_signature`, `retry_of_run_id` (FK `agent_runs`, `SET NULL`), `steps_count`, `mechanical_steps` e `tool_call_count`, todos nulos nas chamadas antigas, e `steps_reported`, com padrão falso. A etapa fica em texto, sem FK para o quadro, para a chamada sobreviver à exclusão do quadro ou do agente (RF-23).
- `usage_record_steps`: FK `CASCADE` para `usage_records`, `position`, `model`, os 4 tipos de token, `text_chars`, `tools` (`JSONB` no PostgreSQL, `JSON` no SQLite) e `UNIQUE (usage_record_id, position)`.
- `usage_triages`: `project_id` (`CASCADE`), `stage_kind`, `stage_key`, `agent_id` (`SET NULL`), `agent_name`, `agent_version`, `decision` (`script`, `smaller_model`, `cache`, `keep`), `decided_by_id` (FK `users`, `SET NULL`) e `decided_at`. Dois índices únicos parciais garantem uma linha por grupo: `(project_id, stage_kind, stage_key, agent_id)` onde `agent_id` não é nulo, e `(project_id, stage_kind, stage_key, agent_name)` onde `agent_id` é nulo.
- `agent_runs.retry_of_run_id`: FK autorreferente, `SET NULL`.
- Índices em `usage_records`: `(project_id, stage_kind, stage_key, agent_name)` para o agrupamento e `(project_id, cost_usd)` para a ordenação por custo.

As colunas `stage_kind` e `stage_key` de `usage_triages` são `NOT NULL`; só as chamadas antigas têm a etapa nula, e elas não entram em grupo.

## Consequências
- A exclusão do projeto apaga chamadas, passos e triagens (CA-16, RF-24); a exclusão do agente ou do quadro mantém a chamada.
- A exclusão de uma execução original limpa `retry_of_run_id` sem apagar a reexecução.
- No SQLite, as FKs só valem com `PRAGMA foreign_keys=ON`; o PostgreSQL sempre as aplica.
- Os campos de `usage_triages` são a leitura do texto da D9 e podem ser ajustados por uma migração nova se a decisão do épico divergir.

## Alternativas
- Guardar o quadro por FK em `usage_records`: a exclusão do quadro perderia a etapa.
- Um único índice único com `COALESCE(agent_id, ...)`: não é portável entre PostgreSQL e SQLite.
- Migrações separadas por tabela: os cards seguintes dependeriam de várias revisões.
