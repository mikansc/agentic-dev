const FORBIDDEN_QUERIES = new Set(['findByTestId', 'findAllByTestId']);

const TS_WRAPPERS = new Set([
  'TSAsExpression',
  'TSTypeAssertion',
  'TSSatisfiesExpression',
  'TSNonNullExpression',
  'ChainExpression',
  'ParenthesizedExpression',
]);

function unwrapExpression(node) {
  let current = node;
  while (current && TS_WRAPPERS.has(current.type)) {
    current = current.expression;
  }
  return current;
}

function getQueryName(calleeNode) {
  const callee = unwrapExpression(calleeNode);
  if (!callee) return null;

  if (callee.type === 'Identifier' && FORBIDDEN_QUERIES.has(callee.name)) {
    return callee.name;
  }

  if (callee.type === 'MemberExpression') {
    const prop = unwrapExpression(callee.property);
    if (!callee.computed && prop?.type === 'Identifier' && FORBIDDEN_QUERIES.has(prop.name)) {
      return prop.name;
    }
    if (
      callee.computed &&
      prop?.type === 'Literal' &&
      typeof prop.value === 'string' &&
      FORBIDDEN_QUERIES.has(prop.value)
    ) {
      return prop.value;
    }
  }

  return null;
}

function isLocationLiteral(argNode) {
  const arg = unwrapExpression(argNode);
  if (!arg) return false;
  if (arg.type === 'Literal' && arg.value === 'location') {
    return true;
  }
  if (
    arg.type === 'TemplateLiteral' &&
    arg.expressions.length === 0 &&
    arg.quasis.length === 1 &&
    arg.quasis[0].value.cooked === 'location'
  ) {
    return true;
  }
  return false;
}

/** @type {import('eslint').Rule.RuleModule} */
export default {
  meta: {
    type: 'problem',
    docs: {
      description:
        "Bloqueia findByTestId/findAllByTestId('location') sobre o LocationProbe sempre montado.",
    },
    schema: [],
    messages: {
      noFindByLocationProbe:
        "O LocationProbe está sempre montado, então {{name}} não espera a navegação. Use `await waitFor(() => expect(screen.getByTestId('location')).toHaveTextContent(...))` ou `await screen.findByText('<rota>')`.",
    },
  },
  create(context) {
    return {
      CallExpression(node) {
        const queryName = getQueryName(node.callee);
        if (!queryName || node.arguments.length < 1) return;
        if (!isLocationLiteral(node.arguments[0])) return;

        context.report({
          node,
          messageId: 'noFindByLocationProbe',
          data: { name: queryName },
        });
      },
    };
  },
};
