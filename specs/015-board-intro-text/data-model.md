# Data Model: Texto de contexto na página do Board

Esta feature não cria nem altera entidades, schemas, migrations ou contratos de API (spec, Assumptions).

O único "dado" novo é uma constante de apresentação no frontend:

| Nome | Tipo | Valor | Origem |
|------|------|-------|--------|
| Texto de contexto do Board | `string` fixa (pt-BR) | "Acompanhe a execução dos cards do projeto. Cada coluna é uma etapa: ao mover um card, os agentes daquela coluna entram em ação." | Spec, Assumptions |

Regras:
- Não depende de `Project` nem de qualquer dado carregado (FR-008).
- Aparece mesmo com o board vazio e com o projeto sem descrição (Edge Cases).
