const SELECTION_ROLES = new Set(['radiogroup', 'listbox', 'radio', 'option']);
const TS_WRAPPERS = new Set(['TSAsExpression', 'TSTypeAssertion', 'TSSatisfiesExpression', 'TSNonNullExpression']);

function unwrapTS(node) {
  let current = node;
  while (current && TS_WRAPPERS.has(current.type)) {
    current = current.expression;
  }
  return current;
}

function normalizeRole(value) {
  if (typeof value !== 'string') {
    return null;
  }
  const role = value.trim().toLowerCase();
  return role === '' ? null : role;
}

function extractRoleValue(attribute) {
  const { value } = attribute;
  if (!value) {
    return null;
  }
  if (value.type === 'Literal' && typeof value.value === 'string') {
    return normalizeRole(value.value);
  }
  if (value.type !== 'JSXExpressionContainer') {
    return null;
  }
  const expression = unwrapTS(value.expression);
  if (!expression) {
    return null;
  }
  if (expression.type === 'Literal' && typeof expression.value === 'string') {
    return normalizeRole(expression.value);
  }
  if (expression.type === 'TemplateLiteral' && expression.expressions.length === 0) {
    return normalizeRole(expression.quasis[0]?.value.cooked ?? '');
  }
  return null;
}

/** @type {import('eslint').Rule.RuleModule} */
export default {
  meta: {
    type: 'problem',
    docs: {
      description:
        'Proíbe escrever à mão os papéis ARIA de seleção (radiogroup, listbox, radio, option) fora de components/ui/.',
    },
    schema: [],
    messages: {
      rawSelectionRole:
        "role='{{role}}' escrito à mão fora de components/ui/ não é permitido. Use RadioGroup, SegmentedControl, Listbox, SelectMenu ou ListboxOption de components/ui/.",
    },
  },
  create(context) {
    return {
      JSXAttribute(node) {
        if (node.name.type !== 'JSXIdentifier' || node.name.name !== 'role') {
          return;
        }
        const role = extractRoleValue(node);
        if (!role || !SELECTION_ROLES.has(role)) {
          return;
        }
        context.report({
          node,
          messageId: 'rawSelectionRole',
          data: { role },
        });
      },
    };
  },
};
