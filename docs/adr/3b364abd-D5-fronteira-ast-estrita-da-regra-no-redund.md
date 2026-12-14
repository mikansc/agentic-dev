# ADR: Critério AST da regra `no-redundant-styled` fora de `components/ui/`

## Contexto
A auditoria mapeou 70 declarações `styled` fora de `components/ui/`: 26 em tags `div`/`span`, 12 em outras tags HTML (`ul`, `ol`, `li`, `main`, `article`, `aside`, `header`, `input`, `pre`, `form`) e 32 já compondo primitivos (`styled(Text)`, `styled(Row)`, `styled(PlainList)`, `styled(InsetCard)`, `styled(MenuAnchor)`, `styled(Link)`, etc.). O `RF-05` exige modo estrito para sinalizar qualquer `styled` fora de `ui/` que defina layout/texto básico coberto por `Stack`/`Row`/`Text`/`Panel`, mesmo com propriedades extras, orientando compor com `styled(Stack)` ou estender `ui/`.

## Decisão
- Aplicar a regra exclusivamente a `styled.<tag>` (MemberExpression sobre `styled`), permitindo `styled(Component)` (CallExpression) como via legítima de composição sobre `Stack`/`Row`/`Text`/`Panel`/`InsetCard`/`PlainList` e componentes de roteamento.
- Analisar apenas declarações CSS no escopo raiz do template literal (ignorando regras dentro de seletores filhos como `&:hover` ou `svg { ... }`).
- Disparar erro com sugestão específica do primitivo quando o bloco raiz contiver:
  1. **Layout flex (`Stack`/`Row`)**: `display: flex` ou `display: inline-flex` (em containers `div`, `section`, `header`, `main`, `aside`, `article`, `ul`, `ol`, `li`, `span`, `p`) — sugerindo `Stack` (quando há `flex-direction: column`) ou `Row`.
  2. **Superfície (`Panel`/`InsetCard`)**: combinação de `background` + `border` + `border-radius` (e/ou `padding`) em containers genéricos — sugerindo `Panel` ou `InsetCard`.
  3. **Tipografia (`Text`/`Muted`)**: `font-size` e/ou `color` em elementos textuais (`span`, `p`, `h1`–`h6`, `strong`, `small`, `em`, `div` sem `display: grid`) — sugerindo `Text` ou `Muted`.
- Excluir da heurística tags de controles nativos/mídia sem primitivo flex/texto equivalente direto (`input`, `pre`, `svg`, `img`, `canvas`) quando não duplicarem `Panel`/`Stack`/`Row`, e containers puramente `display: grid` (`AppShell`, `IdeaChatPage.Layout`, `UsageCards.Grid`, `UserForm.Form`).

## Consequências
- **Positivas**: Enforça composição sobre `components/ui/` de forma determinística e sem falsos positivos em layouts CSS Grid do shell ou em `styled(Stack)`/`styled(Row)`.
- **Negativas**: Demanda refatoração de ~20–25 `styled.<tag>` existentes no baseline para `styled(Stack)`/`styled(Row)`/`styled(Text)`/`styled(InsetCard)`/`styled(PlainList)`.

## Alternativas
- **Bloquear apenas quando 100% das propriedades são de layout/texto**: rejeitada por contrariar a decisão estrita do PRD.
- **Bloquear `styled.<tag>` para qualquer CSS fora de `ui/`**: excessivamente restritiva para grids de página, `Terminal.Screen` (`pre`) e `SelectCheck` (`input`).