# ADR: Vínculos manuais de decisões e requisitos nas colunas JSON do card

## Contexto
Cards manuais precisam carregar decisões técnicas e requisitos do PRD, com os mesmos efeitos dos cards gerados: contexto ao agente, prevenção de duplicidade, relatório e links. Esses efeitos já leem `task_cards.decision_keys` e `requirement_refs`.

## Decisão
Gravar os vínculos manuais nessas mesmas colunas JSON. A API de cards passa a aceitá-los na criação e na edição, com validação no backend.

## Consequências
- Os efeitos do RF-16 vêm sem alterar os consumidores.
- Sem migração.
- Sem integridade referencial: chaves de decisões removidas ficam como histórico, e após reconfirmar o PRD podem colidir com chaves novas, como já acontece nos cards gerados.

## Alternativas
- Tabela de ligação com chave estrangeira para `tech_decisions.id`: mais íntegra, mas exige migração e reescrita dos consumidores.