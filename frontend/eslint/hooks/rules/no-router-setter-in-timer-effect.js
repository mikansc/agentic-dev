const TS_WRAPPERS = new Set([
  'TSAsExpression',
  'TSTypeAssertion',
  'TSSatisfiesExpression',
  'TSNonNullExpression',
  'TSParenthesizedType',
]);

const EFFECT_HOOKS = new Set(['useEffect', 'useLayoutEffect']);
const TIMER_FUNCTIONS = new Set(['setTimeout', 'setInterval']);
const TIMER_GLOBALS = new Set(['window', 'globalThis', 'self']);

const EXCEPTION_COMMENT =
  /(router-setter-timer-exception|identidade\s+do\s+setter\s+intencional)/i;

function unwrapTS(node) {
  let current = node;
  while (current && TS_WRAPPERS.has(current.type)) {
    current = current.expression ?? current.typeAnnotation;
  }
  return current;
}

function getCalleeName(node) {
  if (!node) return null;
  if (node.type === 'Identifier') return node.name;
  if (node.type === 'MemberExpression' && !node.computed && node.property.type === 'Identifier') {
    return node.property.name;
  }
  return null;
}

function isHookCall(node, names) {
  if (!node || node.type !== 'CallExpression') return false;
  const name = getCalleeName(node.callee);
  return names.has(name);
}

function isTimerCall(node) {
  if (!node || node.type !== 'CallExpression') return false;
  const callee = unwrapTS(node.callee);
  if (!callee) return false;
  if (callee.type === 'Identifier') {
    return TIMER_FUNCTIONS.has(callee.name);
  }
  if (
    callee.type === 'MemberExpression' &&
    !callee.computed &&
    callee.object.type === 'Identifier' &&
    TIMER_GLOBALS.has(callee.object.name) &&
    callee.property.type === 'Identifier'
  ) {
    return TIMER_FUNCTIONS.has(callee.property.name);
  }
  return false;
}

function bodySchedulesTimer(node) {
  let found = false;
  const visit = (current) => {
    if (found || !current || typeof current !== 'object' || !current.type) return;
    if (isTimerCall(current)) {
      found = true;
      return;
    }
    for (const key of Object.keys(current)) {
      if (key === 'parent') continue;
      const value = current[key];
      if (Array.isArray(value)) {
        for (const item of value) visit(item);
      } else if (value && typeof value === 'object' && value.type) {
        visit(value);
      }
    }
  };
  visit(node);
  return found;
}

function hasExceptionComment(node, sourceCode) {
  const candidates = [node];
  let current = node.parent;
  while (
    current &&
    (TS_WRAPPERS.has(current.type) ||
      (current.type === 'UnaryExpression' && current.operator === 'void'))
  ) {
    candidates.push(current);
    current = current.parent;
  }
  if (current?.type === 'ExpressionStatement') {
    candidates.push(current);
  }

  for (const candidate of candidates) {
    const prevToken = sourceCode.getTokenBefore(candidate);
    const hasMatch = sourceCode
      .getCommentsBefore(candidate)
      .filter((comment) => !prevToken || comment.loc.start.line > prevToken.loc.end.line)
      .some((comment) => EXCEPTION_COMMENT.test(comment.value));
    if (hasMatch) {
      return true;
    }
  }
  return false;
}

function collectFunctionScope(functionNode) {
  const routerSetters = new Set();
  const callbacks = [];
  const effects = [];

  const addDeclaration = (declarator) => {
    const init = declarator.init ? unwrapTS(declarator.init) : null;
    if (!init || init.type !== 'CallExpression') return;
    const hookName = getCalleeName(init.callee);

    if (declarator.id.type === 'ArrayPattern' && hookName === 'useSearchParams') {
      const setter = declarator.id.elements[1];
      if (setter?.type === 'Identifier') {
        routerSetters.add(setter.name);
      }
      return;
    }

    if (declarator.id.type === 'Identifier') {
      if (hookName === 'useNavigate') {
        routerSetters.add(declarator.id.name);
        return;
      }
      if (hookName === 'useCallback') {
        const deps = unwrapTS(init.arguments[1]);
        if (deps && deps.type === 'ArrayExpression') {
          const depNames = [];
          for (const element of deps.elements) {
            const unwrapped = element ? unwrapTS(element) : null;
            if (unwrapped?.type === 'Identifier') {
              depNames.push(unwrapped.name);
            }
          }
          callbacks.push({ name: declarator.id.name, depNames });
        }
      }
    }
  };

  const visit = (node) => {
    if (!node || typeof node !== 'object' || !node.type) return;
    if (node !== functionNode && /Function/.test(node.type)) return;
    if (node.type === 'VariableDeclaration') {
      for (const declarator of node.declarations) addDeclaration(declarator);
      return;
    }
    if (node.type === 'CallExpression' && isHookCall(node, EFFECT_HOOKS)) {
      effects.push(node);
      return;
    }
    for (const key of Object.keys(node)) {
      if (key === 'parent') continue;
      const value = node[key];
      if (Array.isArray(value)) {
        for (const item of value) visit(item);
      } else if (value && typeof value === 'object' && value.type) {
        visit(value);
      }
    }
  };

  if (functionNode.body) visit(functionNode.body);

  // Propagate router setter instability to useCallback wrappers that depend on them.
  let changed = true;
  while (changed) {
    changed = false;
    for (const cb of callbacks) {
      if (routerSetters.has(cb.name)) continue;
      if (cb.depNames.some((depName) => routerSetters.has(depName))) {
        routerSetters.add(cb.name);
        changed = true;
      }
    }
  }

  return { routerSetters, effects };
}

/** @type {import('eslint').Rule.RuleModule} */
export default {
  meta: {
    type: 'problem',
    docs: {
      description:
        'Bloqueia useEffect/useLayoutEffect com setTimeout/setInterval cujo array de dependências inclui setter de router instável (useSearchParams, useNavigate ou useCallback dependente deles).',
    },
    schema: [],
    messages: {
      routerSetterInTimerEffect:
        "Efeito com timer depende do setter de router instável '{{dependency}}'. Leia o setter atual via ref ou useEffectEvent para não reiniciar o debounce quando outro parâmetro da URL mudar.",
    },
  },
  create(context) {
    const filename = context.filename ?? context.getFilename?.() ?? '';
    if (/\.(test|spec)\.[^.]+$/i.test(filename)) {
      return {};
    }

    const sourceCode = context.sourceCode ?? context.getSourceCode();

    return {
      'FunctionDeclaration, FunctionExpression, ArrowFunctionExpression'(functionNode) {
        if (!functionNode.body) return;
        const scope = collectFunctionScope(functionNode);
        if (scope.effects.length === 0 || scope.routerSetters.size === 0) return;

        for (const effect of scope.effects) {
          const callback = unwrapTS(effect.arguments[0]);
          const deps = unwrapTS(effect.arguments[1]);
          if (!callback?.body || !deps || deps.type !== 'ArrayExpression') continue;
          if (!bodySchedulesTimer(callback.body)) continue;
          if (hasExceptionComment(effect, sourceCode)) continue;

          for (const rawDep of deps.elements) {
            if (!rawDep || rawDep.type === 'SpreadElement') continue;
            const dep = unwrapTS(rawDep);
            if (dep?.type === 'Identifier' && scope.routerSetters.has(dep.name)) {
              context.report({
                node: rawDep,
                messageId: 'routerSetterInTimerEffect',
                data: { dependency: dep.name },
              });
            }
          }
        }
      },
    };
  },
};
