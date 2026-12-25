# ADR: Persistência da origem do passo e contadores por chamada

## Contexto
A divisão por origem precisa aparecer no detalhe da chamada, na tabela por agente/versão e nos Candidatos à economia. `candidates.py` agrega em SQL sobre contadores por chamada para nunca carregar um ano de chamadas em memória, e `summarize` lê só colunas de `usage_records`. Os passos ficam em `usage_record_steps`, até 500 por chamada.

## Decisão
- `usage_record_steps` ganha `origin`, anulável.
- `usage_records` ganha `origin_reported`, `main_steps`, `subagent_steps` e os quatro tipos de token por origem (`main_*`, `subagent_*`), calculados por `record_usage` a partir dos passos, só quando todos os passos têm origem.
- Chamadas antigas, de Runners antigos, do agy, da Plataforma ou com algum passo sem origem ficam com `origin_reported = false` e os contadores nulos.
- Não há preenchimento retroativo.

## Consequências
- As agregações por origem são somas de colunas, sem join com os passos.
- Zero de subagente em chamada informada é dado real; NULL significa não identificado.
- `usage_records` fica mais larga; os contadores são imutáveis depois da inserção.

## Alternativas
- Cálculo na leitura com join nos passos: custo proporcional ao número de passos.
- Tabela lateral por origem: join a mais em toda agregação.
- Coluna JSON: soma em SQL não portável.

## Notas de implementação
- `origin_reported` só vale `true` com todos os passos com origem e sem corte no teto de 500 passos; nesse caso os contadores `main_*` e `subagent_*` são gravados, e zero é dado real. Caso contrário ficam nulos.
- A migração é `backend/alembic/versions/0059_usage_step_origin.py`; o cálculo está em `record_usage` (`backend/app/services/usage.py`).
