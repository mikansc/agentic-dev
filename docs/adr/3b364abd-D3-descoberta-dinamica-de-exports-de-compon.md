# ADR: Resolução AST dinâmica do barrel `components/ui/index.ts`

## Contexto
`frontend/src/components/ui/index.ts` reexporta 17 módulos via `export * from './<modulo>'`, expondo ~172 símbolos. O `RF-04` exige leitura dinâmica desses exports para impedir que novos `styled` fora de `ui/` colidam com nomes do Design System.

## Decisão
- Implementar `loadUiExports(barrelPath)` em `frontend/eslint/design-system/utils/ui-exports.js` lendo `index.ts` e seguindo `ExportAllDeclaration` e `ExportNamedDeclaration` (ignorando `exportKind === 'type'` ou `TypeAlias`/`Interface`, mantendo todos os símbolos de valor exportados) usando `@typescript-eslint/parser` já instalado.
- Fazer cache do `Set<string>` por caminho absoluto do barrel (e `mtimeMs` se necessário para sessões de editor/IDE com ESLint persistente), garantindo custo O(1) por arquivo analisado.
- Na regra `no-ui-name-collision`, verificar `VariableDeclarator` cujo `init` seja `styled.*`, `styled(...)` ou encadeamento com `.attrs(...)`/`.withConfig(...)` e reportar erro quando `id.name` pertencer ao `Set`.

## Consequências
- **Positivas**: Sempre sincronizado com novos primitivos adicionados a `components/ui/`; zero execução de código da aplicação; determinístico e instantâneo no CI e em IDEs.
- **Negativas**: Assume que o barrel `components/ui/index.ts` usa reexports locais relativos (padrão já garantido por `components/ui/index.test.ts`).

## Alternativas
- **Lista estática mantida manualmente**: viola `RF-04`.
- **Regex sobre `export const/function`**: frágil com reexports, aliases e código comentado.