const TS_WRAPPERS = new Set([
  'TSAsExpression',
  'TSTypeAssertion',
  'TSSatisfiesExpression',
  'TSNonNullExpression',
  'TSInstantiationExpression',
  'ChainExpression',
  'ParenthesizedExpression',
]);

const IGNORED_AST_KEYS = new Set([
  'loc',
  'range',
  'start',
  'end',
  'parent',
  'tokens',
  'comments',
  'leadingComments',
  'trailingComments',
  'extra',
]);

const EXCEPTION_COMMENT =
  /tautological-expect-exception|asser[cç][aã]o\s+tautol[oó]gica\s+intencional/i;

function unwrapExpression(node) {
  let current = node;
  while (current && TS_WRAPPERS.has(current.type)) {
    current = current.expression;
  }
  return current;
}

function unwrapTopLevelAwait(node) {
  let current = unwrapExpression(node);
  while (current && current.type === 'AwaitExpression') {
    current = unwrapExpression(current.argument);
  }
  return current;
}

function isPropertyName(memberNode, name) {
  return (
    !memberNode.computed &&
    memberNode.property &&
    memberNode.property.type === 'Identifier' &&
    memberNode.property.name === name
  );
}

function isExpectCall(node) {
  if (!node || node.type !== 'CallExpression') return false;
  const callee = unwrapExpression(node.callee);
  if (!callee) return false;
  if (callee.type === 'Identifier' && callee.name === 'expect') {
    return true;
  }
  if (
    callee.type === 'MemberExpression' &&
    isPropertyName(callee, 'soft')
  ) {
    const obj = unwrapExpression(callee.object);
    return Boolean(obj && obj.type === 'Identifier' && obj.name === 'expect');
  }
  return false;
}

/**
 * Resolves a matcher call such as:
 * - expect(actual).toBe(expected)
 * - expect.soft(actual).toEqual(expected)
 * - expect(actual).resolves.toBe(expected)
 * - expect(actual).rejects.toEqual(expected)
 *
 * Returns null if the call is negated via `.not`.
 */
function parseExpectMatcherCall(callNode) {
  const callee = unwrapExpression(callNode.callee);
  if (!callee || callee.type !== 'MemberExpression') return null;
  if (callee.computed || !callee.property || callee.property.type !== 'Identifier') {
    return null;
  }

  let current = unwrapExpression(callee.object);
  let sawModifier = false;

  while (current && current.type === 'MemberExpression') {
    if (isPropertyName(current, 'not')) {
      return null;
    }
    if (!sawModifier && (isPropertyName(current, 'resolves') || isPropertyName(current, 'rejects'))) {
      sawModifier = true;
      current = unwrapExpression(current.object);
      continue;
    }
    return null;
  }

  if (!isExpectCall(current)) return null;
  if (current.arguments.length < 1 || callNode.arguments.length < 1) return null;

  return {
    actual: current.arguments[0],
    expected: callNode.arguments[0],
    matcher: callee.property.name,
    hasPromiseModifier: sawModifier,
  };
}

function areNodesEquivalent(rawA, rawB) {
  const a = unwrapExpression(rawA);
  const b = unwrapExpression(rawB);

  if (a === b) return true;
  if (!a || !b || a.type !== b.type) return false;

  if (a.type === 'Literal') {
    if (a.regex || b.regex) {
      return Boolean(
        a.regex &&
          b.regex &&
          a.regex.pattern === b.regex.pattern &&
          a.regex.flags === b.regex.flags,
      );
    }
    if (a.bigint !== undefined || b.bigint !== undefined) {
      return a.bigint === b.bigint;
    }
    return typeof a.value === typeof b.value && Object.is(a.value, b.value);
  }

  if (a.type === 'TemplateElement') {
    return a.value?.raw === b.value?.raw && a.value?.cooked === b.value?.cooked;
  }

  const keysA = Object.keys(a).filter((key) => !IGNORED_AST_KEYS.has(key));
  const keysB = Object.keys(b).filter((key) => !IGNORED_AST_KEYS.has(key));
  if (keysA.length !== keysB.length) return false;

  for (const key of keysA) {
    const valA = a[key];
    const valB = b[key];

    if (valA === valB) continue;
    if (Array.isArray(valA) || Array.isArray(valB)) {
      if (!Array.isArray(valA) || !Array.isArray(valB) || valA.length !== valB.length) {
        return false;
      }
      for (let i = 0; i < valA.length; i += 1) {
        if (!areNodesEquivalent(valA[i], valB[i])) return false;
      }
      continue;
    }
    if (valA && valB && typeof valA === 'object' && typeof valB === 'object') {
      if (!areNodesEquivalent(valA, valB)) return false;
      continue;
    }
    return false;
  }

  return true;
}

function hasLeadingExceptionComment(node, sourceCode) {
  if (!node.loc) return false;
  const comments = sourceCode.getCommentsBefore(node);
  let expectedLine = node.loc.start.line;
  for (let i = comments.length - 1; i >= 0; i -= 1) {
    const comment = comments[i];
    if (!comment.loc) continue;
    if (comment.loc.end.line > expectedLine) continue;
    if (expectedLine - comment.loc.end.line > 1) break;
    const tokenBefore = sourceCode.getTokenBefore(comment);
    const sameLineAsPreviousToken =
      tokenBefore &&
      tokenBefore.loc &&
      tokenBefore.loc.end.line === comment.loc.start.line;
    if (comment.loc.end.line < node.loc.start.line && sameLineAsPreviousToken) {
      break;
    }
    if (
      comment.loc.end.line === node.loc.start.line &&
      sameLineAsPreviousToken &&
      tokenBefore.value === ';'
    ) {
      break;
    }
    if (EXCEPTION_COMMENT.test(comment.value)) {
      return true;
    }
    expectedLine = comment.loc.start.line;
  }
  return false;
}

function hasTrailingExceptionComment(node, sourceCode) {
  if (!node.loc) return false;
  return sourceCode
    .getCommentsAfter(node)
    .some(
      (comment) =>
        comment.loc &&
        comment.loc.start.line === node.loc.end.line &&
        EXCEPTION_COMMENT.test(comment.value),
    );
}

function hasExceptionComment(node, sourceCode) {
  let current = node;
  while (current) {
    if (
      current.type === 'ArrowFunctionExpression' ||
      current.type === 'FunctionExpression'
    ) {
      break;
    }
    if (hasLeadingExceptionComment(current, sourceCode)) {
      return true;
    }
    if (hasTrailingExceptionComment(current, sourceCode)) {
      return true;
    }
    if (current.type.endsWith('Statement') || current.type.endsWith('Declaration')) {
      break;
    }
    current = current.parent;
  }
  return false;
}

/** @type {import('eslint').Rule.RuleModule} */
export default {
  meta: {
    type: 'problem',
    docs: {
      description:
        'Bloqueia asserções tautológicas em que o valor esperado chama a mesma função com os mesmos argumentos do valor sob teste.',
    },
    schema: [],
    messages: {
      tautologicalExpect:
        "Asserção tautológica: '{{actual}}' é comparado com a mesma chamada via '.{{matcher}}(...)'. Use um valor esperado literal ou calculado por caminho independente.",
    },
  },
  create(context) {
    const sourceCode = context.sourceCode ?? context.getSourceCode();

    return {
      CallExpression(node) {
        const parsed = parseExpectMatcherCall(node);
        if (!parsed) return;

        let actual = unwrapExpression(parsed.actual);
        let expected = unwrapExpression(parsed.expected);
        if (parsed.hasPromiseModifier) {
          actual = unwrapTopLevelAwait(actual);
          expected = unwrapTopLevelAwait(expected);
        } else if (
          actual?.type === 'AwaitExpression' &&
          expected?.type === 'AwaitExpression'
        ) {
          actual = unwrapExpression(actual.argument);
          expected = unwrapExpression(expected.argument);
        }
        if (!actual || !expected) return;
        if (actual.type !== 'CallExpression' || expected.type !== 'CallExpression') return;

        if (!areNodesEquivalent(actual, expected)) return;
        if (hasExceptionComment(node, sourceCode)) return;

        context.report({
          node,
          messageId: 'tautologicalExpect',
          data: {
            actual: sourceCode.getText(parsed.actual),
            matcher: parsed.matcher,
          },
        });
      },
    };
  },
};
