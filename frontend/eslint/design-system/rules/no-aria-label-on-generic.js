const GENERIC_TAGS = new Set(['div', 'span', 'Row', 'Stack', 'InsetCard']);
// Panel renders a <section> by default, so it is only generic when polymorphed to div/span.
const POLYMORPHIC_SECTION_TAGS = new Set(['Panel']);
const GENERIC_ELEMENTS = new Set(['div', 'span']);
const NON_SEMANTIC_ROLES = new Set(['generic', 'presentation', 'none']);
const NAMING_ATTRIBUTES = new Set(['aria-label', 'aria-labelledby']);
const TS_WRAPPERS = new Set(['TSAsExpression', 'TSTypeAssertion', 'TSSatisfiesExpression', 'TSNonNullExpression']);

function unwrapTS(node) {
  let current = node;
  while (current && TS_WRAPPERS.has(current.type)) {
    current = current.expression;
  }
  return current;
}

/** Static string value of a JSX attribute, `null` when empty, `undefined` when dynamic. */
function staticStringValue(attribute) {
  const { value } = attribute;
  if (!value) {
    return null;
  }
  if (value.type === 'Literal' && typeof value.value === 'string') {
    return value.value;
  }
  if (value.type !== 'JSXExpressionContainer') {
    return undefined;
  }
  const expression = unwrapTS(value.expression);
  if (expression?.type === 'Literal' && typeof expression.value === 'string') {
    return expression.value;
  }
  if (expression?.type === 'TemplateLiteral' && expression.expressions.length === 0) {
    return expression.quasis[0]?.value.cooked ?? '';
  }
  return undefined;
}

function findAttribute(node, name) {
  return node.attributes.find(
    (attribute) =>
      attribute.type === 'JSXAttribute' && attribute.name.type === 'JSXIdentifier' && attribute.name.name === name,
  );
}

/** `true` when an explicit `role` gives the element a semantic role (or cannot be resolved statically). */
function hasSemanticRole(node) {
  const attribute = findAttribute(node, 'role');
  if (!attribute) {
    return false;
  }
  const value = staticStringValue(attribute);
  if (value === undefined) {
    return true;
  }
  const role = (value ?? '').trim().toLowerCase().split(/\s+/)[0];
  return role !== '' && !NON_SEMANTIC_ROLES.has(role);
}

/** The element a polymorphic primitive renders: `undefined` = its default, `null` = unknown (dynamic `as`). */
function renderedElement(node) {
  const attribute = findAttribute(node, 'as');
  if (!attribute) {
    return undefined;
  }
  const value = staticStringValue(attribute);
  return value === undefined ? null : (value ?? '').trim().toLowerCase();
}

function isGenericElement(name, node) {
  if (name === 'div' || name === 'span') {
    return true;
  }
  const element = renderedElement(node);
  if (element === null) {
    return false;
  }
  if (GENERIC_TAGS.has(name)) {
    return element === undefined || GENERIC_ELEMENTS.has(element);
  }
  return POLYMORPHIC_SECTION_TAGS.has(name) && element !== undefined && GENERIC_ELEMENTS.has(element);
}

/** @type {import('eslint').Rule.RuleModule} */
export default {
  meta: {
    type: 'problem',
    docs: {
      description:
        'Proíbe aria-label/aria-labelledby em elementos com papel implícito generic (div, span, Row, Stack, InsetCard, Panel as=div/span) sem role semântico.',
    },
    schema: [],
    messages: {
      namedGeneric:
        "{{attribute}} em <{{name}}> (papel implícito 'generic') é ignorado por tecnologias assistivas. Adicione um role semântico (ex.: role=\"group\") ou um 'as' semântico (ex.: as=\"section\").",
    },
  },
  create(context) {
    return {
      JSXOpeningElement(node) {
        if (node.name.type !== 'JSXIdentifier') {
          return;
        }
        const { name } = node.name;
        if (!GENERIC_TAGS.has(name) && !POLYMORPHIC_SECTION_TAGS.has(name)) {
          return;
        }
        // A spread may carry role/as/aria-* that cannot be resolved statically.
        if (node.attributes.some((attribute) => attribute.type === 'JSXSpreadAttribute')) {
          return;
        }
        const naming = node.attributes.find(
          (attribute) =>
            attribute.type === 'JSXAttribute' &&
            attribute.name.type === 'JSXIdentifier' &&
            NAMING_ATTRIBUTES.has(attribute.name.name),
        );
        if (!naming || !isGenericElement(name, node) || hasSemanticRole(node)) {
          return;
        }
        context.report({
          node: naming,
          messageId: 'namedGeneric',
          data: { attribute: naming.name.name, name },
        });
      },
    };
  },
};
