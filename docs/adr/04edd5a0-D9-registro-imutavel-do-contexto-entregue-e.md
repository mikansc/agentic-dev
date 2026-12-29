# ADR: Tabela agent_run_contexts para o contexto entregue

## Contexto
Hoje a execução registra uma única versão consumida (`consumed_handoff_id`) e a resposta bruta repassada (`chained_input`). O PRD exige registrar todas as versões, os campos recebidos, ausentes e cortados, o tamanho e o texto exato do contexto variável, de forma imutável e retida enquanto a execução existir (RF-17, RNF-06).

## Decisão
Criar `agent_run_contexts` (1:1 com `agent_runs`, só INSERT), gravada pelo backend no momento da composição. As colunas legadas de `agent_runs` deixam de ser escritas e são mantidas para a série histórica. Execuções sem registro mostram sem registro do contexto.

## Consequências
- A listagem de execuções continua leve e o texto é carregado sob demanda.
- O armazenamento cresce de forma proporcional ao contexto entregue.
- A visibilidade herda a da execução e do card.

## Alternativas
- **Colunas em agent_runs:** listagens pesadas.
- **Storage externo:** infraestrutura nova.
- **Remover colunas legadas já:** perde a série pré-virada.