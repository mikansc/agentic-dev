# ADR: Detecção AST de estilos inline estáticos e estratégia de migração do baseline

## Contexto
A auditoria encontrou 91 ocorrências de `style={{...}}` em 44 arquivos (excluindo testes): 86 puramente estáticas, 1 acessando `theme.colors.bg` (`UsageAgentTable.tsx:75`), 4 genuinamente dinâmicas (`kanban/Card.tsx:191`, `settings/StepEditor.tsx:36`, `ui/select-menu.tsx:310`, `ui/tooltip.tsx:103`), além de 6 `style={shrink}` (constante estática em `UsageFilters.tsx:21`) e 1 `style={style}` dinâmico (`PhaseCardRow.tsx:222`).

## Decisão
- Definir uma função pura `isStaticStyleValue(node)` que classifica como estático: `Literal`, `TemplateLiteral` sem expressões, `UnaryExpression` sobre valor estático, `TSAsExpression`/`TSTypeAssertion` sobre valor estático e `MemberExpression` enraizada em `theme`.
- Em `style={{ ... }}`: reportar erro para cada `Property` cuja chave não comece com `--` e cujo valor satisfaça `isStaticStyleValue` (permitindo objetos mistos somente se todas as chaves estáticas forem removidas, ou seja, reportando pontualmente a chave estática).
- Em `style={ident}`: resolver no escopo do arquivo se `ident` é um `const` inicializado com `ObjectExpression` contendo propriedade estática não-`--*`, reportando erro nesse caso; permitir qualquer variável derivada de hook/props/função.
- Na migração do baseline (`RF-08`), eliminar padrões repetitivos estendendo primitivos de `components/ui/` onde há reuso claro (ex.: `Text` com `margin: 0` ou prop de espaçamento/quebra de linha, `Stack`/`Row` com `$flex` se recorrente, e `Muted` em `modal.tsx` usando `$size="md"` em vez de `style={{ fontSize: 13 }}`) e converter os demais para componentes compostos `styled(...)`.

## Consequências
- **Positivas**: Zero falsos positivos em `dnd-kit` e posicionamento dinâmico; fecha a brecha trivial de extrair um objeto literal para `const`; reduz código repetitivo no JSX.
- **Negativas**: Estender props em primitivos de `components/ui/` requer atualizar seus testes unitários e manter a API de `ui/` enxuta para não virar uma biblioteca de utility props.

## Alternativas
- **Checar apenas `JSXAttribute` com `ObjectExpression` literal**: mais simples, porém deixaria `UsageFilters.tsx` com `style={shrink}` estático sem migração.
- **Bloquear todo atributo `style`**: incompatível com `RF-03` e `US-02`.