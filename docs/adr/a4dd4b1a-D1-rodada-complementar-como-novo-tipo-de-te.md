# ADR: Rodada técnica complementar (aditiva)

## Contexto
Depois da primeira aprovação, a única forma de abrir uma rodada técnica é `submit_review`, que exige marcar decisões como Revisar, invalida a aprovação e devolve o épico para planejamento. Demandas que só acrescentam decisões acabavam virando cards manuais soltos.

## Decisão
Criar o tipo de rodada `complement` em `tech_rounds`, com as colunas `objective` (obrigatória na abertura) e `cancelled_at`, e o endpoint `POST /projects/{project_id}/epics/{epic_id}/technical/complement` com corpo `{objective}`.

A rodada abre em épicos ativos com decisões, nos estados `planning`, `prepare_failed` ou `executing`. Fica bloqueada com rodada aberta, turno em andamento, job do épico em andamento, produto em revisão, épico concluído ou épico arquivado. A abertura não altera aprovação nem status. A rodada reutiliza a conversa técnica existente.

## Consequências
- Abrir não invalida a aprovação nem interrompe a execução.
- Uma migração adiciona duas colunas anuláveis.
- O frontend e o MCP ganham uma ação nova.
- Tudo que trata `TechRoundKind` precisa considerar `complement`.

## Alternativas
- Reaproveitar `review` com uma flag: semântica ambígua.
- Guardar o objetivo só na mensagem da conversa: sem dado estruturado para relatório e métricas.
- Uma conversa nova por rodada: duplica histórico e uso.