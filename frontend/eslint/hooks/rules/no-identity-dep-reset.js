const TS_WRAPPERS = new Set([
  'TSAsExpression',
  'TSTypeAssertion',
  'TSSatisfiesExpression',
  'TSNonNullExpression',
  'TSParenthesizedType',
]);

const PRIMITIVE_TYPE_NODES = new Set([
  'TSStringKeyword',
  'TSNumberKeyword',
  'TSBooleanKeyword',
  'TSBigIntKeyword',
  'TSSymbolKeyword',
  'TSNullKeyword',
  'TSUndefinedKeyword',
  'TSVoidKeyword',
  'TSNeverKeyword',
]);

const REFERENCE_TYPE_NAMES = new Set([
  'Array',
  'ReadonlyArray',
  'Set',
  'ReadonlySet',
  'Map',
  'ReadonlyMap',
  'WeakMap',
  'WeakSet',
  'Record',
  'Date',
  'RegExp',
  'Promise',
  'Error',
]);

const PRIMITIVE_PROPERTY_NAMES = new Set([
  'id',
  'name',
  'title',
  'description',
  'text',
  'message',
  'label',
  'key',
  'prefix',
  'status',
  'type',
  'mode',
  'tab',
  'column',
  'length',
  'size',
  'count',
  'index',
  'page',
  'limit',
  'offset',
  'total',
  'url',
  'path',
  'pathname',
  'hash',
  'href',
  'username',
  'email',
  'role',
  'online',
  'archived',
  'dirty',
  'ready',
  'open',
  'opened',
  'closed',
  'enabled',
  'visible',
  'selected',
  'expanded',
  'collapsed',
  'matched',
  'empty',
  'valid',
  'invalid',
  'unknown',
  'notFound',
  'tail',
  'created_at',
  'updated_at',
  'last_seen_at',
]);

const REFERENCE_PROPERTY_NAMES = new Set([
  'data',
  'items',
  'list',
  'results',
  'rows',
  'columns',
  'parameters',
  'files',
  'definition',
  'project_defaults',
  'options',
  'values',
  'config',
  'settings',
  'state',
  'draft',
  'payload',
  'headers',
  'response',
  'params',
  'errors',
  'warnings',
  'skills',
  'steps',
  'cards',
  'runners',
  'machines',
  'projects',
  'agents',
  'templates',
  'repos',
  'repositories',
  'owners',
  'boards',
  'epics',
  'messages',
  'lines',
  'groups',
  'stages',
  'calls',
  'usages',
  'commands',
  'usages',
]);

const BOOLEAN_NAMES = new Set([
  'open',
  'opened',
  'closed',
  'enabled',
  'disabled',
  'visible',
  'ready',
  'dirty',
  'active',
  'loading',
  'pending',
  'online',
  'selected',
  'expanded',
  'collapsed',
  'mounted',
  'focused',
  'hovered',
  'matched',
  'empty',
  'valid',
  'invalid',
  'unknown',
  'notFound',
  'tail',
  'archived',
  'show',
  'hide',
]);

const NUMBER_NAMES = new Set([
  'count',
  'length',
  'size',
  'index',
  'page',
  'limit',
  'offset',
  'total',
  'position',
  'width',
  'height',
  'top',
  'left',
]);

const PRIMITIVE_SUFFIXES = [
  'Id',
  'Key',
  'Name',
  'Status',
  'Type',
  'Mode',
  'Tab',
  'Title',
  'Description',
  'Text',
  'Message',
  'Label',
  'Prefix',
  'Column',
  'Path',
  'Pathname',
  'Username',
  'Email',
  'Role',
  'Url',
  'Uri',
  'Hash',
  'Count',
  'Length',
  'Size',
  'Index',
  'Page',
  'Limit',
  'Offset',
  'Total',
  'At',
  'Time',
  'Timestamp',
  'Duration',
  'Ms',
  'Delay',
  'Interval',
  'Timeout',
];

const FUNCTION_LIKE_PREFIX = /^(on[A-Z]|handle[A-Z]|set[A-Z]|register[A-Z]|unregister[A-Z]|toggle[A-Z]|clear[A-Z]|run[A-Z])/;

const PRIMITIVE_CALLS = new Set([
  'Boolean',
  'String',
  'Number',
  'BigInt',
  'parseInt',
  'parseFloat',
  'isNaN',
  'isFinite',
  'encodeURIComponent',
  'decodeURIComponent',
]);

const PRIMITIVE_METHODS = new Set([
  'trim',
  'trimStart',
  'trimEnd',
  'toLowerCase',
  'toUpperCase',
  'includes',
  'startsWith',
  'endsWith',
  'indexOf',
  'lastIndexOf',
  'charAt',
  'getTime',
  'now',
  'toISOString',
  'toString',
  'join',
]);

const EFFECT_HOOKS = new Set(['useEffect', 'useLayoutEffect']);
const STABLE_CALLS = new Set(['useCallback', 'useRef', 'useQueryClient', 'useEffectEvent', 'useDispatch']);
const PRIMITIVE_CALL_METHODS = new Set(['stringify', 'now', 'isArray', 'is']);

const EXCEPTION_COMMENT =
  /(identity-dep-reset-exception|identidade\s+(?:de\s+refer[eê]ncia\s+)?intencional)/i;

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

function getPropertyName(member) {
  if (!member || member.type !== 'MemberExpression') return null;
  if (!member.computed && member.property.type === 'Identifier') return member.property.name;
  if (member.property.type === 'Literal' && typeof member.property.value === 'string') {
    return member.property.value;
  }
  return null;
}

function flattenPattern(pattern, output, fallbackKey) {
  const current = pattern?.type === 'AssignmentPattern' ? pattern.left : pattern;
  if (!current) return;
  if (current.type === 'Identifier') {
    output.push({ name: current.name, key: fallbackKey, pattern: pattern ?? current });
    return;
  }
  if (current.type === 'ObjectPattern') {
    for (const prop of current.properties) {
      if (prop.type === 'RestElement') continue;
      const key =
        prop.key.type === 'Identifier'
          ? prop.key.name
          : prop.key.type === 'Literal'
            ? String(prop.key.value)
            : null;
      if (!key) continue;
      flattenPattern(prop.value, output, key);
    }
  }
}

function collectTypeMembers(members) {
  const fields = new Map();
  for (const member of members) {
    if (member.type !== 'TSPropertySignature' && member.type !== 'TSMethodSignature') continue;
    const name =
      member.key.type === 'Identifier'
        ? member.key.name
        : member.key.type === 'Literal'
          ? String(member.key.value)
          : null;
    if (!name) continue;
    fields.set(
      name,
      member.type === 'TSMethodSignature'
        ? { type: 'TSFunctionType' }
        : member.typeAnnotation?.typeAnnotation ?? null,
    );
  }
  return fields;
}

function typeLiteralMembers(node) {
  if (!node) return [];
  if (node.type === 'TSInterfaceDeclaration') return node.body.body;
  if (node.type === 'TSTypeLiteral') return node.members;
  if (node.typeAnnotation?.type === 'TSTypeLiteral') return node.typeAnnotation.members;
  return [];
}

function findTopLevelMaps(programNode) {
  const declarations = new Map();
  const interfaces = new Map();

  for (const statement of programNode.body) {
    const declaration =
      statement.type === 'VariableDeclaration'
        ? statement
        : statement.type === 'ExportNamedDeclaration' &&
            statement.declaration?.type === 'VariableDeclaration'
          ? statement.declaration
          : null;
    if (declaration) {
      for (const declarator of declaration.declarations) {
        if (declarator.id.type !== 'Identifier') continue;
        declarations.set(declarator.id.name, {
          init: declarator.init ? unwrapTS(declarator.init) : null,
          kind: declaration.kind,
          module: true,
        });
      }
      continue;
    }
    if (statement.type === 'TSInterfaceDeclaration') {
      interfaces.set(statement.id.name, collectTypeMembers(typeLiteralMembers(statement)));
      continue;
    }
    if (statement.type === 'TSTypeAliasDeclaration') {
      const typeNode = unwrapTS(statement.typeAnnotation);
      if (typeNode?.type === 'TSTypeLiteral') {
        interfaces.set(statement.id.name, collectTypeMembers(typeLiteralMembers(typeNode)));
      }
      continue;
    }
    if (statement.type === 'ExportNamedDeclaration' && statement.declaration?.type === 'TSInterfaceDeclaration') {
      interfaces.set(
        statement.declaration.id.name,
        collectTypeMembers(typeLiteralMembers(statement.declaration)),
      );
    }
  }
  return { declarations, interfaces };
}

function classifyTypeNode(typeNode, interfaces) {
  const node = unwrapTS(typeNode);
  if (!node) return null;
  if (PRIMITIVE_TYPE_NODES.has(node.type)) return 'primitive';
  if (node.type === 'TSLiteralType') return 'primitive';
  if (node.type === 'TSArrayType' || node.type === 'TSTupleType' || node.type === 'TSTypeLiteral') {
    return 'reference';
  }
  if (node.type === 'TSObjectKeyword' || node.type === 'TSIndexedAccessType') return 'reference';
  if (node.type === 'TSFunctionType' || node.type === 'TSConstructorType') return 'stable';
  if (node.type === 'TSUnknownKeyword' || node.type === 'TSAnyKeyword') return 'unknown';
  if (node.type === 'TSTypeOperator') return classifyTypeNode(node.typeAnnotation, interfaces);
  if (node.type === 'TSUnionType' || node.type === 'TSIntersectionType') {
    const kinds = node.types.map((item) => classifyTypeNode(item, interfaces) ?? 'unknown');
    if (kinds.includes('reference')) return 'reference';
    if (kinds.every((kind) => kind === 'primitive')) return 'primitive';
    if (kinds.every((kind) => kind === 'stable')) return 'stable';
    return 'unknown';
  }
  if (node.type === 'TSTypeReference') {
    const name = node.typeName.type === 'Identifier' ? node.typeName.name : null;
    if (!name) return 'reference';
    if (REFERENCE_TYPE_NAMES.has(name)) return name === 'Error' ? 'unknown' : 'reference';
    if (name === 'Function') return 'stable';
    if (interfaces.has(name)) return 'reference';
    if (/^[A-Z]$/.test(name)) return 'unknown';
    return 'reference';
  }
  if (node.type === 'TSQualifiedName') return 'reference';
  return null;
}

function classifyName(name) {
  if (!name) return 'unknown';
  if (FUNCTION_LIKE_PREFIX.test(name)) return 'stable';
  if (BOOLEAN_NAMES.has(name) || /^(is|has|should|can|did|will|show|can)[A-Z]/.test(name)) {
    return 'primitive';
  }
  if (NUMBER_NAMES.has(name) || /(Ms|Delay|Interval|Timeout|At|Time|Timestamp|Duration)$/.test(name) || /_at$/.test(name)) {
    return 'primitive';
  }
  if (PRIMITIVE_PROPERTY_NAMES.has(name)) return 'primitive';
  if (PRIMITIVE_SUFFIXES.some((suffix) => name.length > suffix.length && name.endsWith(suffix))) {
    return 'primitive';
  }
  if (name === 'value' || name === 'content') return 'unknown';
  return 'unknown';
}

function isPrimitivePropertyName(name) {
  if (!name) return false;
  if (PRIMITIVE_PROPERTY_NAMES.has(name)) return true;
  if (BOOLEAN_NAMES.has(name) || NUMBER_NAMES.has(name)) return true;
  if (/(Id|Key|Name|Status|Type|Mode|Title|Description|Text|Message|Label|Prefix|Count|Length|Size|Index|Page|Total|At|Time|Url|Path|Pathname|Username|Email|Role|Hash)$/.test(name)) {
    return true;
  }
  if (/(_id|_key|_name|_status|_type|_count|_size|_length|_at)$/.test(name)) return true;
  return false;
}

function isReferencePropertyName(name) {
  if (!name) return false;
  return REFERENCE_PROPERTY_NAMES.has(name);
}

function isExceptionCommentValue(value) {
  return EXCEPTION_COMMENT.test(value);
}

function hasExceptionComment(node, sourceCode) {
  let current = node;
  for (let depth = 0; current && depth < 3; depth += 1) {
    if (sourceCode.getCommentsBefore(current).some((comment) => isExceptionCommentValue(comment.value))) {
      return true;
    }
    if (sourceCode.getCommentsAfter(current).some((comment) => isExceptionCommentValue(comment.value))) {
      return true;
    }
    current = current.parent;
  }
  return false;
}

function createClassifier({ moduleDeclarations, interfaces }) {
  function classifyExpression(input, scope, seen) {
    const node = unwrapTS(input);
    if (!node) return 'unknown';
    if (node.type === 'Literal') return node.regex ? 'reference' : 'primitive';
    if (node.type === 'TemplateLiteral') return 'primitive';
    if (
      node.type === 'UnaryExpression' ||
      node.type === 'BinaryExpression' ||
      node.type === 'UpdateExpression' ||
      node.type === 'AssignmentExpression'
    ) {
      return 'primitive';
    }
    if (node.type === 'ConditionalExpression') {
      return combineBranches(
        classifyExpression(node.consequent, scope, seen),
        classifyExpression(node.alternate, scope, seen),
      );
    }
    if (node.type === 'LogicalExpression') {
      return combineBranches(
        classifyExpression(node.left, scope, seen),
        classifyExpression(node.right, scope, seen),
      );
    }
    if (node.type === 'SequenceExpression') {
      return classifyExpression(node.expressions.at(-1), scope, seen);
    }
    if (
      node.type === 'ObjectExpression' ||
      node.type === 'ArrayExpression' ||
      node.type === 'NewExpression' ||
      node.type === 'ClassExpression' ||
      node.type === 'JSXElement' ||
      node.type === 'JSXFragment'
    ) {
      return 'reference';
    }
    if (node.type === 'ArrowFunctionExpression' || node.type === 'FunctionExpression') {
      return 'stable';
    }
    if (node.type === 'Identifier') return classifyIdentifier(node, scope, seen);
    if (node.type === 'MemberExpression') return classifyMember(node, scope, seen);
    if (node.type === 'CallExpression') return classifyCall(node, scope, seen);
    if (node.type === 'AwaitExpression' || node.type === 'YieldExpression') return 'unknown';
    if (node.type === 'TaggedTemplateExpression') return 'unknown';
    return 'unknown';
  }

  function combineBranches(left, right) {
    if (left === 'primitive' && right === 'primitive') return 'primitive';
    if (left === 'reference' || right === 'reference') return 'reference';
    if (left === 'stable' && right === 'stable') return 'stable';
    if ((left === 'unknown' && right === 'primitive') || (left === 'primitive' && right === 'unknown')) {
      return 'unknown';
    }
    return left === right ? left : 'unknown';
  }

  function classifyIdentifier(node, scope, seen) {
    const name = node.name;
    if (name === 'undefined' || name === 'NaN' || name === 'Infinity') return 'primitive';
    if (seen.has(name)) return 'unknown';
    const nextSeen = new Set(seen);
    nextSeen.add(name);

    const parameter = scope.params.get(name);
    if (parameter) {
      if (parameter.typeNode) {
        const kind = classifyTypeNode(parameter.typeNode, interfaces);
        if (kind === 'primitive' || kind === 'reference' || kind === 'stable') return kind;
      }
      if (parameter.defaultValue) {
        const kind = classifyExpression(parameter.defaultValue, scope, nextSeen);
        if (kind !== 'unknown') return kind;
      }
      return classifyName(name);
    }

    const local = scope.declarations.get(name) ?? moduleDeclarations.get(name);
    if (local) {
      if (local.module && local.kind === 'const') {
        if (!local.init) return classifyName(name);
        const kind = classifyExpression(local.init, scope, nextSeen);
        return kind === 'primitive' || kind === 'stable' ? kind : 'stable';
      }
      if (local.init) {
        const hookName = local.init.type === 'CallExpression' ? getCalleeName(local.init.callee) : null;
        if (hookName && STABLE_CALLS.has(hookName)) return 'stable';
        if (hookName === 'useState') {
          const kind = classifyStateValue(local.init, scope, nextSeen);
          if (kind !== 'unknown') return kind;
        }
        if (hookName === 'useMemo') {
          const kind = classifyMemoValue(local.init, scope, nextSeen);
          if (kind !== 'unknown') return kind;
        }
        const kind = classifyExpression(local.init, scope, nextSeen);
        if (kind !== 'unknown') return kind;
      }
      return classifyName(name);
    }
    return classifyName(name);
  }

  function classifyStateValue(call, scope, seen) {
    const init = unwrapTS(call.arguments[0]);
    if (!init) return 'unknown';
    if (init.type === 'ArrowFunctionExpression' || init.type === 'FunctionExpression') {
      return classifyReturnedExpression(init, scope, seen);
    }
    return classifyExpression(init, scope, seen);
  }

  function classifyMemoValue(call, scope, seen) {
    const factory = unwrapTS(call.arguments[0]);
    if (!factory || (factory.type !== 'ArrowFunctionExpression' && factory.type !== 'FunctionExpression')) {
      return 'unknown';
    }
    return classifyReturnedExpression(factory, scope, seen);
  }

  function classifyReturnedExpression(fn, scope, seen) {
    if (fn.body.type !== 'BlockStatement') return classifyExpression(fn.body, scope, seen);
    const returnStatement = fn.body.body.find((statement) => statement.type === 'ReturnStatement');
    if (!returnStatement?.argument) return 'unknown';
    return classifyExpression(returnStatement.argument, scope, seen);
  }

  function classifyMember(node, scope, seen) {
    const propertyName = getPropertyName(node);
    if (!propertyName) return 'unknown';
    if (propertyName === 'current') return 'unknown';
    if (isPrimitivePropertyName(propertyName)) return 'primitive';
    if (isReferencePropertyName(propertyName)) return 'reference';
    if (propertyName === 'length' || propertyName === 'size') return 'primitive';
    const nameKind = classifyName(propertyName);
    if (nameKind === 'primitive' || nameKind === 'stable') return nameKind;
    return 'reference';
  }

  function classifyCall(node, scope, seen) {
    const calleeName = getCalleeName(node.callee);
    if (calleeName) {
      if (PRIMITIVE_CALLS.has(calleeName)) return 'primitive';
      if (STABLE_CALLS.has(calleeName)) return 'stable';
      if (calleeName === 'useState') return 'reference';
      if (calleeName === 'useMemo') return classifyMemoValue(node, scope, seen);
      if (calleeName === 'Date' && node.callee.type === 'Identifier') return 'primitive';
      if (PRIMITIVE_CALL_METHODS.has(calleeName)) return 'primitive';
      if (node.callee.type === 'MemberExpression') {
        if (node.callee.object.type === 'Identifier' && node.callee.object.name === 'Math') {
          return 'primitive';
        }
        if (PRIMITIVE_METHODS.has(calleeName)) return 'primitive';
      }
      if (REFERENCE_TYPE_NAMES.has(calleeName)) return 'reference';
      const nameKind = classifyName(calleeName);
      if (nameKind === 'primitive' || nameKind === 'stable') return nameKind;
    }
    if (node.callee.type === 'MemberExpression') {
      const propertyName = getPropertyName(node.callee);
      if (propertyName && PRIMITIVE_METHODS.has(propertyName)) return 'primitive';
      if (propertyName && PRIMITIVE_CALL_METHODS.has(propertyName)) return 'primitive';
    }
    return 'unknown';
  }

  return { classifyExpression };
}

function getParamTypeMap(patternTypeNode, interfaces) {
  const node = unwrapTS(patternTypeNode);
  if (!node) return null;
  if (node.type === 'TSTypeLiteral') return collectTypeMembers(node.members);
  if (node.type === 'TSTypeReference' && node.typeName.type === 'Identifier') {
    return interfaces.get(node.typeName.name) ?? null;
  }
  return null;
}

function collectFunctionScope(functionNode) {
  const declarations = new Map();
  const setters = new Set();
  const effects = [];

  const addDeclaration = (declarator, kind) => {
    if (declarator.id.type === 'Identifier') {
      declarations.set(declarator.id.name, {
        init: declarator.init ? unwrapTS(declarator.init) : null,
        kind,
        module: false,
      });
      return;
    }
    if (declarator.id.type === 'ArrayPattern' && declarator.init?.type === 'CallExpression') {
      const hookName = getCalleeName(declarator.init.callee);
      if (hookName === 'useState' || hookName === 'React.useState') {
        const setter = declarator.id.elements[1];
        if (setter?.type === 'Identifier') setters.add(setter.name);
      }
    }
  };

  const visit = (node) => {
    if (!node || typeof node !== 'object' || !node.type) return;
    if (node !== functionNode && /Function/.test(node.type)) return;
    if (node.type === 'VariableDeclaration') {
      for (const declarator of node.declarations) addDeclaration(declarator, node.kind);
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
  return { declarations, setters, effects };
}

function collectParams(functionNode, interfaces) {
  const params = new Map();
  for (const rawParam of functionNode.params) {
    const param = rawParam.type === 'AssignmentPattern' ? rawParam.left : rawParam;
    const defaultValue = rawParam.type === 'AssignmentPattern' ? rawParam.right : null;
    const typeNode = rawParam.typeAnnotation?.typeAnnotation ?? param.typeAnnotation?.typeAnnotation ?? null;
    if (param.type === 'Identifier') {
      params.set(param.name, { typeNode, defaultValue });
      continue;
    }
    if (param.type === 'ObjectPattern') {
      const typeMap = getParamTypeMap(typeNode, interfaces);
      const entries = [];
      flattenPattern(param, entries, null);
      for (const entry of entries) {
        const propDefault =
          entry.pattern?.type === 'AssignmentPattern'
            ? entry.pattern.right
            : entry.pattern?.type === 'Property' && entry.pattern.value?.type === 'AssignmentPattern'
              ? entry.pattern.value.right
              : defaultValue;
        params.set(entry.name, {
          typeNode: typeMap?.get(entry.key) ?? null,
          defaultValue: propDefault,
        });
      }
    }
  }
  return params;
}

function expressionCallsSetter(node, setters) {
  let found = false;
  const visit = (current) => {
    if (found || !current || typeof current !== 'object' || !current.type) return;
    if (/Function/.test(current.type)) return;
    if (current.type === 'CallExpression') {
      const callee = unwrapTS(current.callee);
      if (callee?.type === 'Identifier' && setters.has(callee.name)) {
        found = true;
        return;
      }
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

/** @type {import('eslint').Rule.RuleModule} */
export default {
  meta: {
    type: 'problem',
    docs: {
      description:
        'Bloqueia useEffect/useLayoutEffect que resetam estado local a partir de dependências de objeto/array (identidade de referência) em vez de uma chave primitiva estável.',
    },
    schema: [],
    messages: {
      identityDepReset:
        "Efeito que atualiza estado local depende de '{{dependency}}' por identidade de objeto/array. Use uma chave estável derivada de id/versão/conteúdo (ex.: resetKey) e leia o snapshot atual via useEffectEvent.",
    },
  },
  create(context) {
    const filename = context.filename ?? context.getFilename?.() ?? '';
    if (/\.(test|spec)\.[^.]+$/i.test(filename)) {
      return {};
    }

    const sourceCode = context.sourceCode ?? context.getSourceCode();
    let moduleMaps = { declarations: new Map(), interfaces: new Map() };

    return {
      Program(node) {
        moduleMaps = findTopLevelMaps(node);
      },
      'FunctionDeclaration, FunctionExpression, ArrowFunctionExpression'(functionNode) {
        if (!functionNode.body) return;
        const scope = collectFunctionScope(functionNode);
        if (scope.effects.length === 0 || scope.setters.size === 0) return;
        const params = collectParams(functionNode, moduleMaps.interfaces);
        const classifier = createClassifier({
          moduleDeclarations: moduleMaps.declarations,
          interfaces: moduleMaps.interfaces,
        });
        const classifyScope = { declarations: scope.declarations, params };
        for (const effect of scope.effects) {
          const deps = unwrapTS(effect.arguments[1]);
          if (!deps || deps.type !== 'ArrayExpression') continue;
          const callback = unwrapTS(effect.arguments[0]);
          if (!expressionCallsSetter(callback?.body, scope.setters)) continue;
          if (hasExceptionComment(effect, sourceCode)) continue;
          for (const dep of deps.elements) {
            if (!dep || dep.type === 'SpreadElement') continue;
            const kind = classifier.classifyExpression(dep, classifyScope, new Set());
            if (kind !== 'reference' && kind !== 'unknown') continue;
            context.report({
              node: dep,
              messageId: 'identityDepReset',
              data: { dependency: sourceCode.getText(dep) },
            });
          }
        }
      },
    };
  },
};
