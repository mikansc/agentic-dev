import tseslint from 'typescript-eslint';
import reactHooks from 'eslint-plugin-react-hooks';
import designSystem from './eslint/design-system/index.js';
import hooks from './eslint/hooks/index.js';
import tests from './eslint/tests/index.js';

const LEGACY_IMPORT_MESSAGE =
  'Import legado bloqueado: componha usando os primitivos de components/ui/.';

// Gate de chaves de cache (issue #448): `queryKey` literal contorna a matriz de invalidação do WebSocket.
const QUERY_KEY_LITERAL_MESSAGE =
  'queryKey literal bloqueada: use queryKeys (chave completa) ou queryKeyPrefixes (invalidação parcial) de hooks/useWebSocket.ts e declare chaves novas em queryKeyInvalidationMatrix.';
// `queryKey` também entre aspas; o array pode vir sob até dois invólucros (cast, ternário, `??`/`||`).
const QUERY_KEY_PROPERTY = "Property:matches([key.name='queryKey'], [key.value='queryKey'])";
const QUERY_KEY_WRAPPER =
  ':matches(TSAsExpression, TSSatisfiesExpression, TSTypeAssertion, TSNonNullExpression, ConditionalExpression, LogicalExpression)';
const QUERY_KEY_LITERAL_SELECTORS = [
  `${QUERY_KEY_PROPERTY} > ArrayExpression`,
  `${QUERY_KEY_PROPERTY} > ${QUERY_KEY_WRAPPER} > ArrayExpression`,
  `${QUERY_KEY_PROPERTY} > ${QUERY_KEY_WRAPPER} > ${QUERY_KEY_WRAPPER} > ArrayExpression`,
].map((selector) => ({ selector, message: QUERY_KEY_LITERAL_MESSAGE }));

export default [
  {
    ignores: ['dist/**', 'node_modules/**', '.vitest/**'],
  },
  {
    files: ['src/**/*.{ts,tsx}'],
    languageOptions: {
      parser: tseslint.parser,
      parserOptions: {
        ecmaVersion: 'latest',
        sourceType: 'module',
        ecmaFeatures: {
          jsx: true,
        },
      },
    },
    plugins: {
      '@typescript-eslint': tseslint.plugin,
      'react-hooks': reactHooks,
      hooks,
      'design-system': designSystem,
    },
    rules: {
      // Regras gerais de TS permanecem desativadas para manter o baseline em zero (RNF-03).
      '@typescript-eslint/no-explicit-any': 'off',
      '@typescript-eslint/no-unused-vars': 'off',

      // Gates de React Hooks com baseline zero (RNF-03).
      'react-hooks/rules-of-hooks': 'error',
      'react-hooks/exhaustive-deps': 'error',
      'hooks/no-identity-dep-reset': 'error',
      'hooks/no-router-setter-in-timer-effect': 'error',

      // Gates de Design System com baseline zero (RF-03, RF-04, RF-05, RF-06, RF-07).
      'design-system/no-ui-name-collision': 'error',
      'design-system/no-disallowed-css-effects': 'error',
      'design-system/no-redundant-styled': 'error',
      'design-system/no-static-inline-style': 'error',
      'design-system/no-raw-css-tokens': 'error',
      'design-system/no-raw-aria-selection-role': 'error',
      'design-system/no-aria-label-on-generic': 'error',
      'design-system/no-unannounced-api-error': 'error',

      // Gate de chaves de cache literais (issue #448); o registro e os testes ficam isentos abaixo.
      'no-restricted-syntax': ['error', ...QUERY_KEY_LITERAL_SELECTORS],

      // Gate de imports legados (RF-02).
      'no-restricted-imports': [
        'error',
        {
          patterns: [
            {
              group: [
                '**/styles/ui',
                '**/styles/ui.*',
                '**/styles/ui/*',
                'styles/ui',
                'styles/ui/*',
              ],
              message: LEGACY_IMPORT_MESSAGE,
            },
            {
              group: [
                '**/components/layout/RouteTabs',
                '**/components/layout/RouteTabs.*',
                'components/layout/RouteTabs',
              ],
              message: LEGACY_IMPORT_MESSAGE,
            },
            {
              group: [
                '**/components/layout/Modal',
                '**/components/layout/Modal.*',
                'components/layout/Modal',
              ],
              message: LEGACY_IMPORT_MESSAGE,
            },
            {
              group: [
                '**/components/common/ConfirmDialog',
                '**/components/common/ConfirmDialog.*',
                'components/common/ConfirmDialog',
              ],
              message: LEGACY_IMPORT_MESSAGE,
            },
          ],
        },
      ],
    },
  },
  {
    files: ['src/components/ui/**'],
    rules: {
      'design-system/no-ui-name-collision': 'off',
      'design-system/no-disallowed-css-effects': 'off',
      'design-system/no-redundant-styled': 'off',
      'design-system/no-raw-aria-selection-role': 'off',
      'design-system/no-aria-label-on-generic': 'off',
    },
  },
  {
    files: ['**/*.test.*'],
    rules: {
      'design-system/no-unannounced-api-error': 'off',
      'design-system/no-redundant-styled': 'off',
      'design-system/no-raw-aria-selection-role': 'off',
      'design-system/no-aria-label-on-generic': 'off',
    },
  },
  {
    // O registro monta as chaves e os testes montam chaves de cache à mão para semear/consultar o cache.
    files: ['src/hooks/useWebSocket.ts', 'src/**/*.{test,spec}.{ts,tsx}'],
    rules: {
      'no-restricted-syntax': 'off',
    },
  },
  {
    files: ['src/styles/theme.ts', 'src/**/*.test.{ts,tsx}'],
    rules: {
      'design-system/no-raw-css-tokens': 'off',
    },
  },
  {
    files: ['src/**/*.{test,spec}.{ts,tsx}'],
    plugins: {
      tests,
    },
    rules: {
      'tests/no-findby-location-probe': 'error',
      'tests/no-tautological-expect': 'error',
    },
  },
  {
    files: ['src/test/utils.tsx'],
    rules: {
      // Gate estrutural: test/utils só expõe os providers/helpers de renderização, nunca reexporta
      // factories, errors ou location (importe direto de src/test/factories, src/test/errors e src/test/location).
      // O bloco substitui as opções de no-restricted-syntax: repete o gate de queryKey literal.
      'no-restricted-syntax': [
        'error',
        ...QUERY_KEY_LITERAL_SELECTORS,
        {
          selector: 'ExportAllDeclaration',
          message: 'Não reexporte módulos em test/utils; importe diretamente de test/factories, test/errors ou test/location.',
        },
        {
          selector: 'ExportNamedDeclaration[source]',
          message: 'Não reexporte módulos em test/utils; importe diretamente de test/factories, test/errors ou test/location.',
        },
      ],
    },
  },
];
