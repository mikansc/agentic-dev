import path from 'node:path';
import { collectStyledImports, isStyledBaseExpression } from '../utils/styled-template.js';
import { loadUiExports } from '../utils/ui-exports.js';

const DEFAULT_BARREL_PATH = path.resolve(
  import.meta.dirname,
  '../../../src/components/ui/index.ts',
);

/** @type {import('eslint').Rule.RuleModule} */
export default {
  meta: {
    type: 'problem',
    docs: {
      description:
        'Proíbe declarar componentes styled fora de components/ui/ com nomes já exportados por components/ui/index.ts.',
    },
    schema: [
      {
        type: 'object',
        properties: {
          barrelPath: { type: 'string' },
        },
        additionalProperties: false,
      },
    ],
    messages: {
      uiNameCollision:
        "O componente styled '{{name}}' colide com um primitivo exportado por components/ui/. Componha usando os primitivos de components/ui/ ou escolha um nome específico do domínio.",
    },
  },
  create(context) {
    const barrelPath = context.options[0]?.barrelPath ?? DEFAULT_BARREL_PATH;
    const uiExports = loadUiExports(barrelPath);
    let styledImports = null;

    return {
      Program(programNode) {
        styledImports = collectStyledImports(programNode);
      },
      VariableDeclarator(node) {
        if (!styledImports || styledImports.styledNames.size === 0) {
          return;
        }
        if (node.id.type !== 'Identifier' || !node.init) {
          return;
        }
        if (
          node.init.type !== 'TaggedTemplateExpression' ||
          !isStyledBaseExpression(node.init.tag, styledImports)
        ) {
          return;
        }

        if (uiExports.has(node.id.name)) {
          context.report({
            node: node.id,
            messageId: 'uiNameCollision',
            data: { name: node.id.name },
          });
        }
      },
    };
  },
};
