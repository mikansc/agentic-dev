# ADR: Composição de Tabelas com Primitivos `ui/table` e Consumo de `theme.chart` em B5

## Contexto
O PRD cita `DataTable` como referência conceitual ao grupo de tabelas da Entrega 1, mas o módulo entregue (`frontend/src/components/ui/table.tsx`) expõe primitivos componíveis (`TableContainer`, `Table`, `Th`, `Td`, `SortableTh`, `PaginationBar`). Além disso, `UsageAgentTable` exportava um `UsageTable` estilizado que aplicava `text-align: right` por `:nth-child`, desalinhando colunas textuais em `UsageCallList`.

## Decisão
Migrar todas as 7 tabelas de B5 (e as demais tabelas de B1/B3/B4) compondo diretamente `TableContainer`, `Table`, `Th`, `Td` (`$align="right"` + `$numeric` explícitos por célula numérica), `SortableTh` e `PaginationBar`, sem introduzir um wrapper `DataTable` genérico. Em `UsageChart`, substituir a paleta manual construída com `theme.colors.*` pelo consumo direto de `theme.chart.series` e `theme.chart.other`.

## Consequências
- Elimina o acoplamento frágil por `:nth-child` e corrige imediatamente o alinhamento de colunas textuais vs numéricas.
- Garante scroll horizontal seguro (`TableContainer`) e foco visível `Blueprint Cobalt` em `SortableTh`.
- Evita editar `components/ui/table.tsx` e `styles/theme.ts` durante a Onda B.

## Alternativas
- **Adicionar um componente `DataTable` orientado a schema de colunas:** exigiria editar `components/ui/` na Onda B e complicaria casos como linhas expansíveis em `UsageAgentTable` e células compostas com links/badges.