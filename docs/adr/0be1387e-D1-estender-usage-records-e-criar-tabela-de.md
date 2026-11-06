# ADR: Chamadas de agente em usage_records e passos em tabela filha

## Contexto
A feature 020 (ADR-0013) grava uma linha por execução em `usage_records`, com totais. A feature atual precisa do detalhe por passo e de dados novos por chamada. O volume esperado é de dezenas a poucas centenas de milhares de passos por ano (RNF-02), e as consultas agrupam em SQL.

## Decisão
Estender `usage_records` com as colunas novas e criar `usage_record_steps`, com `tools` em `JSONB`. Não há backfill: as chamadas anteriores continuam sem passos. A chamada é idempotente pelos `UNIQUE` existentes em `agent_run_id` e `discover_turn_id`, e os passos pela `UNIQUE (usage_record_id, position)`. A exclusão do projeto cascateia para chamadas e passos.

## Consequências
- O dashboard da feature 020 continua intacto.
- Os índices novos aumentam o custo de escrita, que é desprezível no volume previsto.
- `usage_records` mistura chamadas com e sem detalhe; `steps_reported` distingue as duas.
- Não há particionamento no v1.

## Alternativas
- Tabela nova `agent_calls`: duplica tokens e custo e exige migrar o dashboard.
- Passos em `JSONB` na chamada: impede consultas por passo e engorda a linha.
- Banco analítico separado: fora de escopo e aumenta o risco operacional.