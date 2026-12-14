# ADR: Arquitetura do plugin ESLint local `design-system` em ESM puro

## Contexto
`frontend/tsconfig.json` tem `noEmit: true` e cobre apenas `src` e `vite.config.ts`. O plugin local precisa ser carregado nativamente pelo ESLint em Node 22 sem build prévio, analisar template literals TypeScript de `styled-components` com interpolações aninhadas e possuir testes unitários rápidos executados no CI (`RNF-02`, `RNF-04`).

## Decisão
- Criar `frontend/eslint/design-system/` em JavaScript ESM puro (`.js`) exportando o objeto de plugin compatível com flat config.
- Centralizar em `utils/styled-template.js` o reconhecimento de `TaggedTemplateExpression` de `styled-components` (rastreando imports de `styled-components`: default `styled`, `css`, `createGlobalStyle`) e a tokenização das declarações `propriedade: valor` e at-rules `@media`, substituindo cada `${expr}` por um marcador indexado para inspecionar tanto literais quanto referências a `theme.*`/`down()`/`up()` sem quebrar em CSS aninhado.
- Testar cada uma das 5 regras com `eslint.RuleTester` (configurado com `@typescript-eslint/parser` e `ecmaFeatures: { jsx: true }`) dentro de testes Vitest com ambiente `node` (`// @vitest-environment node`), executados automaticamente por `npm test`.

## Consequências
- **Positivas**: Zero passo de build para rodar `npm run lint`; `npm test` valida tanto a aplicação quanto as regras de lint; alta velocidade e determinismo.
- **Negativas**: O scanner CSS customizado precisa tratar cuidadosamente comentários CSS (`/* ... */`), blocos aninhados (`&:hover { ... }`, `@media { ... }`) e `css\`...\`` aninhados — exigindo boa cobertura de casos de borda no `RuleTester`.

## Alternativas
- **Plugin em TypeScript com build prévio (`dist-eslint/`)**: rejeitada por exigir pipeline de build antes do lint e artefatos intermediários.
- **PostCSS dentro de regras ESLint**: rejeitada por contrariar a decisão do PRD de evitar parsers CSS secundários acoplados a interpolações TS.