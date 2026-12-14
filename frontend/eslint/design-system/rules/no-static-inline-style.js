const TS_WRAPPERS = new Set(['TSAsExpression', 'TSTypeAssertion', 'TSSatisfiesExpression']);

function unwrapTS(node) {
  let current = node;
  while (current && TS_WRAPPERS.has(current.type)) {
    current = current.expression;
  }
  return current;
}

function isThemeMemberExpression(node) {
  if (!node || node.type !== 'MemberExpression' || node.computed) {
    return false;
  }
  if (node.object.type === 'Identifier') {
    return node.object.name === 'theme';
  }
  return isThemeMemberExpression(node.object);
}

function isStaticStyleValue(rawNode) {
  const node = unwrapTS(rawNode);
  if (!node) {
    return false;
  }
  if (node.type === 'Literal') {
    return true;
  }
  if (node.type === 'UnaryExpression') {
    return isStaticStyleValue(node.argument);
  }
  if (node.type === 'TemplateLiteral') {
    return node.expressions.length === 0;
  }
  if (node.type === 'MemberExpression') {
    return isThemeMemberExpression(node);
  }
  return false;
}

function getPropertyName(prop) {
  if (!prop || prop.type !== 'Property') {
    return null;
  }
  if (!prop.computed && prop.key.type === 'Identifier') {
    return prop.key.name;
  }
  if (prop.key.type === 'Literal' && typeof prop.key.value === 'string') {
    return prop.key.value;
  }
  return null;
}

function isPureStaticStyleObject(objNode) {
  if (!objNode || objNode.type !== 'ObjectExpression' || objNode.properties.length === 0) {
    return false;
  }
  let hasStaticNonCustom = false;
  for (const prop of objNode.properties) {
    if (prop.type !== 'Property') {
      return false;
    }
    const name = getPropertyName(prop);
    if (!name) {
      return false;
    }
    if (name.startsWith('--')) {
      continue;
    }
    if (!isStaticStyleValue(prop.value)) {
      return false;
    }
    hasStaticNonCustom = true;
  }
  return hasStaticNonCustom;
}

function collectModuleStaticConsts(programNode) {
  const result = new Map();
  for (const stmt of programNode.body) {
    const decl =
      stmt.type === 'VariableDeclaration'
        ? stmt
        : stmt.type === 'ExportNamedDeclaration' && stmt.declaration?.type === 'VariableDeclaration'
          ? stmt.declaration
          : null;
    if (!decl || decl.kind !== 'const') {
      continue;
    }
    for (const declarator of decl.declarations) {
      if (declarator.id.type !== 'Identifier' || !declarator.init) {
        continue;
      }
      const init = unwrapTS(declarator.init);
      if (isPureStaticStyleObject(init)) {
        result.set(declarator.id.name, declarator);
      }
    }
  }
  return result;
}

function resolvesToDeclarator(context, expr, declarator) {
  const sourceCode = context.sourceCode ?? context.getSourceCode?.();
  const scope = sourceCode?.getScope ? sourceCode.getScope(expr) : context.getScope?.();
  if (!scope) {
    return true;
  }
  let current = scope;
  while (current) {
    const variable = current.set.get(expr.name);
    if (variable) {
      return variable.defs.some((def) => def.node === declarator);
    }
    current = current.upper;
  }
  return false;
}

/** @type {import('eslint').Rule.RuleModule} */
export default {
  meta: {
    type: 'problem',
    docs: {
      description:
        'Bloqueia propriedades estáticas em style={{...}} e objetos const estáticos de módulo em style={ident}, preservando expressões dinâmicas e custom properties --*.',
    },
    schema: [],
    messages: {
      staticInlineStyle:
        "Estilo inline estático '{{property}}' não é permitido. Use props dos primitivos de components/ui/ ou styled-components.",
      staticStyleIdentifier:
        "Objeto de estilo estático '{{name}}' não é permitido em style={...}. Use props dos primitivos de components/ui/ ou styled-components.",
    },
  },
  create(context) {
    const filename = context.filename ?? context.getFilename?.() ?? '';
    if (/\.(test|spec)\.[^.]+$/i.test(filename)) {
      return {};
    }

    let staticModuleConsts = new Map();

    return {
      Program(programNode) {
        staticModuleConsts = collectModuleStaticConsts(programNode);
      },
      JSXAttribute(node) {
        if (node.name.type !== 'JSXIdentifier' || node.name.name !== 'style') {
          return;
        }
        if (!node.value || node.value.type !== 'JSXExpressionContainer') {
          return;
        }

        const expr = unwrapTS(node.value.expression);
        if (!expr) {
          return;
        }

        if (expr.type === 'ObjectExpression') {
          for (const prop of expr.properties) {
            if (prop.type !== 'Property') {
              continue;
            }
            const propName = getPropertyName(prop);
            if (!propName || propName.startsWith('--')) {
              continue;
            }
            if (isStaticStyleValue(prop.value)) {
              context.report({
                node: prop,
                messageId: 'staticInlineStyle',
                data: { property: propName },
              });
            }
          }
          return;
        }

        if (expr.type === 'Identifier') {
          const declarator = staticModuleConsts.get(expr.name);
          if (declarator && resolvesToDeclarator(context, expr, declarator)) {
            context.report({
              node,
              messageId: 'staticStyleIdentifier',
              data: { name: expr.name },
            });
          }
        }
      },
    };
  },
};
