# ADR: Produto em revisão como marca dentro de planning

## Contexto
Reabrir a conversa de produto de um épico em `planning` bloqueia o refinamento técnico e a aprovação até um PRD novo ser confirmado. O PRD deixou em aberto se isso vira um `EpicStatus` novo ou uma marca.

## Decisão
Criar `Epic.product_review_at` (timestamp nulo). O épico continua em `planning`. Um guard único bloqueia as ações técnicas e a aprovação com `conflito`.

## Consequências
Não se mexe nos switches por status do backend, do MCP e do front. O estado precisa ser exposto em `EpicRead` e respeitado em cada ação técnica. A edição manual do PRD segue permitida e será sobrescrita pela confirmação do PRD novo.

## Alternativas
- Novo `EpicStatus.PRODUCT_REVIEW`: torna o estado explícito, mas toca em todo código que consulta status e em `REVIEWABLE`.
- Derivar o estado da ideia de produto (`refining` com `epic_id` preenchido): sem coluna, mas implícito e caro de consultar em listas.