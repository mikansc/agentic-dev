import tseslint from 'typescript-eslint';
import reactHooks from 'eslint-plugin-react-hooks';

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
    },
    rules: {
      // Regras gerais de TS e React Hooks iniciam desativadas para manter o baseline em zero (RNF-03).
      '@typescript-eslint/no-explicit-any': 'off',
      '@typescript-eslint/no-unused-vars': 'off',
      'react-hooks/rules-of-hooks': 'off',
      'react-hooks/exhaustive-deps': 'off',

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
];
