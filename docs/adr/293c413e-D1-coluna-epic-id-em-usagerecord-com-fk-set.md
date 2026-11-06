# ADR: epic_id no UsageRecord

## Contexto
O consumo só era visto por projeto, agente, modelo, origem e status. O vínculo com o épico existia de forma indireta (card, execução, ideia), o que exigiria joins e falharia quando o card ou a execução fossem excluídos.

## Decisão
Adicionar `usage_records.epic_id` (UUID nulável, FK `epics.id`, `ON DELETE SET NULL`) e o índice `(project_id, epic_id)`. O valor é gravado quando o uso é registrado.

## Consequências
Agregar e filtrar por épico não faz join. Registros de épicos excluídos viram 'Sem épico'. Todo caminho que cria `UsageRecord` precisa informar o épico.

## Alternativas
- Derivar o épico por join com card, execução e ideia: lento e frágil após exclusões.
- `ON DELETE CASCADE`: apaga o histórico de custo junto com o épico.
- Tabela de ligação separada: mais complexidade sem ganho.