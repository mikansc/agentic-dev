import tseslint from 'typescript-eslint';
import reactHooks from 'eslint-plugin-react-hooks';
import designSystem from './eslint/design-system/index.js';
import hooks from './eslint/hooks/index.js';
import tests from './eslint/tests/index.js';

const LEGACY_IMPORT_MESSAGE =
  'Import legado bloqueado: componha usando os primitivos de components/ui/.';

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
      'design-system/no-redundant-styled': 'off',
      'design-system/no-raw-aria-selection-role': 'off',
      'design-system/no-aria-label-on-generic': 'off',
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
      'tests/no-tautological-expect': 'error',
    },
  },
  {
    files: ['src/test/utils.tsx'],
    rules: {
      // Gate estrutural: test/utils só expõe os providers/helpers de renderização, nunca reexporta
      // factories, errors ou location (importe direto de src/test/factories, src/test/errors e src/test/location).
      'no-restricted-syntax': [
        'error',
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
