# ADR: Configuração única de ESLint em Flat Config ESM para gates de Design System

## Contexto
`frontend/package.json` usa `"type": "module"`, Vite 8, TypeScript 5.9 e React 19, e hoje possui apenas `typecheck` e `test`, sem nenhum linter. O PRD define que toda validação de Design System (JSX, imports e CSS em `styled-components`) deve ocorrer em uma única ferramenta determinística sem bloquear o baseline por regras gerais de TS/React não relacionadas ao tema.

## Decisão
- Instalar `eslint`, `typescript-eslint` e `eslint-plugin-react-hooks` como `devDependencies` em `frontend/package.json` e adicionar o script `"lint": "eslint ."`.
- Criar `frontend/eslint.config.js` em formato flat config ESM ignorando `dist/**` e aplicando `@typescript-eslint/parser` a `src/**/*.{ts,tsx}`.
- Configurar `no-restricted-imports` em `error` com `patterns` cobrindo `**/styles/ui`, `**/components/layout/RouteTabs`, `**/components/layout/Modal` e `**/components/common/ConfirmDialog` (com e sem extensão).
- Configurar as 5 regras do plugin local `design-system/*` em `error` com overrides de caminho para `src/components/ui/**`, `src/styles/theme.ts` e `**/*.test.{ts,tsx}`.
- Registrar `typescript-eslint` e `eslint-plugin-react-hooks` mantendo em `off` ou `warn` regras que disparem no baseline atual fora do escopo de design system.

## Consequências
- **Positivas**: Parser único, setup alinhado ao ecossistema ESM/ESLint 9+, execução rápida em CI e bloqueio determinístico exclusivo nos critérios do design system.
- **Negativas**: Regras gerais de qualidade TS/React não bloqueiam PRs ainda; precisam ser habilitadas incrementalmente no futuro.

## Alternativas
- **ESLint + Stylelint (`postcss-styled-syntax`)**: descartada pelo PRD por custo de manutenção de dois parsers e instabilidade com interpolações TS.
- **Presets `recommended` inteiros em `error`**: descartada por violar `RNF-03` e inflar o escopo de migração do baseline.