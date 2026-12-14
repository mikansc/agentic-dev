import {
  classifyStyledTag,
  collectStyledImports,
  flattenTemplateLiteral,
  scanCssDeclarations,
} from '../utils/styled-template.js';

const DISALLOWED_PROPERTIES = new Set(['box-shadow', 'backdrop-filter', '-webkit-backdrop-filter']);
const LINEAR_GRADIENT_RE = /linear-gradient\s*\(/i;

/** @type {import('eslint').Rule.RuleModule} */
export default {
  meta: {
    type: 'problem',
    docs: {
      description:
        'Bloqueia box-shadow, backdrop-filter e linear-gradient( em styled-components fora de components/ui/.',
    },
    schema: [],
    messages: {
      disallowedEffect:
        "Efeito CSS '{{effect}}' não é permitido fora de components/ui/. Componha usando os primitivos e tokens de components/ui/.",
    },
  },
  create(context) {
    let styledImports = null;

    return {
      Program(programNode) {
        styledImports = collectStyledImports(programNode);
      },
      TaggedTemplateExpression(node) {
        if (!styledImports) {
          return;
        }

        const tagKind = classifyStyledTag(node.tag, styledImports);
        if (!tagKind) {
          return;
        }

        const { text } = flattenTemplateLiteral(node.quasi);
        const declarations = scanCssDeclarations(text);

        for (const decl of declarations) {
          if (DISALLOWED_PROPERTIES.has(decl.property)) {
            context.report({
              node,
              messageId: 'disallowedEffect',
              data: { effect: decl.property },
            });
            continue;
          }

          if (LINEAR_GRADIENT_RE.test(decl.value)) {
            context.report({
              node,
              messageId: 'disallowedEffect',
              data: { effect: 'linear-gradient(' },
            });
          }
        }
      },
    };
  },
};
