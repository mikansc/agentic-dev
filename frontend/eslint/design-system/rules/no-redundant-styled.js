import {
  collectStyledImports,
  flattenTemplateLiteral,
  getStyledHtmlTag,
  scanRootCssDeclarations,
} from '../utils/styled-template.js';

const TARGET_TAGS = new Set([
  'div',
  'span',
  'section',
  'p',
  'article',
  'header',
  'ul',
  'ol',
  'li',
  'h1',
  'h2',
  'h3',
  'h4',
  'h5',
  'h6',
]);

const TEXT_TAGS = new Set(['span', 'p', 'h1', 'h2', 'h3', 'h4', 'h5', 'h6']);

const FLEX_LAYOUT_PROPERTIES = [
  'flex-direction',
  'gap',
  'row-gap',
  'column-gap',
  'align-items',
  'justify-content',
  'flex-wrap',
];

/**
 * Sugere o primitivo de layout flex adequado conforme a tag e direção.
 *
 * @param {string} tagName
 * @param {Map<string, string>} props
 * @returns {string}
 */
function suggestFlexPrimitive(tagName, props) {
  if (tagName === 'ul' || tagName === 'ol') {
    return 'PlainList';
  }
  const direction = props.get('flex-direction')?.toLowerCase() ?? '';
  if (direction.startsWith('column')) {
    return 'Stack';
  }
  return 'Row';
}

/** @type {import('eslint').Rule.RuleModule} */
export default {
  meta: {
    type: 'problem',
    docs: {
      description:
        'Impede que styled.<htmlTag> fora de components/ui/ redefina layout flex, superfície de painel ou tipografia já cobertos pelos primitivos de components/ui/.',
    },
    schema: [],
    messages: {
      redundantFlex:
        "Evite 'styled.{{tag}}' para layout flex ({{reason}}). Componha com 'styled({{primitive}})' ou use os primitivos de components/ui/.",
      redundantSurface:
        "Evite 'styled.{{tag}}' para superfície de painel (background + border + border-radius + padding). Componha com 'styled(Panel)' ou 'styled(InsetCard)' de components/ui/.",
      redundantTypography:
        "Evite 'styled.{{tag}}' para tipografia básica ({{reason}}). Componha com 'styled(Text)' ou 'styled(Muted)' de components/ui/.",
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

        const tagName = getStyledHtmlTag(node.tag, styledImports);
        if (!tagName || !TARGET_TAGS.has(tagName)) {
          return;
        }

        const { text } = flattenTemplateLiteral(node.quasi);
        const declarations = scanRootCssDeclarations(text);
        if (declarations.length === 0) {
          return;
        }

        const props = new Map();
        for (const decl of declarations) {
          props.set(decl.property, decl.value);
        }

        const hasBackground = props.has('background') || props.has('background-color');
        const hasBorder = props.has('border');
        const hasRadius = props.has('border-radius');
        const hasPadding =
          props.has('padding') || props.has('padding-inline') || props.has('padding-block');

        if (hasBackground && hasBorder && hasRadius && hasPadding) {
          context.report({
            node,
            messageId: 'redundantSurface',
            data: { tag: tagName },
          });
          return;
        }

        const displayValue = props.get('display')?.toLowerCase();
        if (displayValue === 'flex' || displayValue === 'inline-flex') {
          const flexProp = FLEX_LAYOUT_PROPERTIES.find((prop) => props.has(prop));
          if (flexProp) {
            context.report({
              node,
              messageId: 'redundantFlex',
              data: {
                tag: tagName,
                reason: `${displayValue} + ${flexProp}`,
                primitive: suggestFlexPrimitive(tagName, props),
              },
            });
            return;
          }
        }

        if (TEXT_TAGS.has(tagName)) {
          const textProps = ['font-size', 'color'].filter((prop) => props.has(prop));
          if (textProps.length > 0) {
            context.report({
              node,
              messageId: 'redundantTypography',
              data: {
                tag: tagName,
                reason: textProps.join(' + '),
              },
            });
          }
        }
      },
    };
  },
};
