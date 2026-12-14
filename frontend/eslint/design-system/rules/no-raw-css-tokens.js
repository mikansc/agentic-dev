import {
  classifyStyledTag,
  collectStyledImports,
  flattenTemplateLiteral,
  scanCssDeclarations,
  stripCssComments,
} from '../utils/styled-template.js';

const SPACING_OR_FONT_PROP_RE = /^(font-size|padding(-[a-z-]+)?|margin(-[a-z-]+)?|(row-|column-)?gap)$/;
const RAW_PX_REM_RE = /(?:^|[\s,(])-?\d+(?:\.\d+)?(px|rem)\b/i;
const RAW_PX_REM_TOKEN_RE = /-?\d+(?:\.\d+)?(px|rem)\b/i;
const Z_INDEX_ALLOWED_LITERALS = new Set(['0', '-1', 'auto', 'inherit', 'unset', 'initial', 'revert']);
const Z_INDEX_INT_RE = /^-?\d+$/;
const MEDIA_WIDTH_FEATURE_RE =
  /\(\s*(?:(?:min-|max-)?width\s*:|[^)]*\bwidth\b[^)]*(?:<=|>=|<|>|=)|[^)]*(?:<=|>=|<|>|=)[^)]*\bwidth\b)/i;

/**
 * Extrai os nós de placeholders `__EXPR_i__` referenciados em um valor CSS.
 *
 * @param {string} value
 * @param {Map<string, import('estree').Expression>} exprByToken
 * @returns {import('estree').Expression[]}
 */
function extractReferencedExpressions(value, exprByToken) {
  const expressions = [];
  const matches = value.matchAll(/__EXPR_\d+__/g);
  for (const match of matches) {
    const expr = exprByToken.get(match[0]);
    if (expr) {
      expressions.push(expr);
    }
  }
  return expressions;
}

/**
 * Coleta valores literais retornados por expressões JS (ex.: ternários, lógicos, arrow functions)
 * para detectar `px`/`rem` ou inteiros de `z-index` escondidos em `${...}`.
 *
 * @param {import('estree').Node | null | undefined} node
 * @param {Array<string | number>} out
 */
function collectReturnedLiterals(node, out) {
  if (!node) {
    return;
  }

  switch (node.type) {
    case 'ArrowFunctionExpression':
    case 'FunctionExpression':
      if (node.body.type === 'BlockStatement') {
        for (const stmt of node.body.body) {
          if (stmt.type === 'ReturnStatement' && stmt.argument) {
            collectReturnedLiterals(stmt.argument, out);
          }
        }
      } else {
        collectReturnedLiterals(node.body, out);
      }
      return;
    case 'ParenthesizedExpression':
    case 'TSAsExpression':
    case 'TSTypeAssertion':
    case 'TSNonNullExpression':
      collectReturnedLiterals(node.expression, out);
      return;
    case 'ConditionalExpression':
      collectReturnedLiterals(node.consequent, out);
      collectReturnedLiterals(node.alternate, out);
      return;
    case 'LogicalExpression':
      collectReturnedLiterals(node.left, out);
      collectReturnedLiterals(node.right, out);
      return;
    case 'Literal':
      if (typeof node.value === 'string' || typeof node.value === 'number') {
        out.push(node.value);
      }
      return;
    case 'UnaryExpression':
      if (node.operator === '-' && node.argument.type === 'Literal' && typeof node.argument.value === 'number') {
        out.push(-node.argument.value);
      }
      return;
    case 'TemplateLiteral':
      for (const quasi of node.quasis) {
        if (quasi.value.raw) {
          out.push(quasi.value.raw);
        }
      }
      for (const expr of node.expressions) {
        collectReturnedLiterals(expr, out);
      }
      return;
    default:
      return;
  }
}

/**
 * Varre blocos `@media <prelude> {` fora de strings e comentários.
 *
 * @param {string} rawCssText
 * @returns {string[]}
 */
function scanMediaPreludes(rawCssText) {
  const clean = stripCssComments(rawCssText);
  const preludes = [];
  let i = 0;
  let quote = null;

  while (i < clean.length) {
    const ch = clean[i];
    if (quote) {
      if (ch === '\\' && i + 1 < clean.length) {
        i += 2;
        continue;
      }
      if (ch === quote) {
        quote = null;
      }
      i += 1;
      continue;
    }

    if (ch === '"' || ch === "'") {
      quote = ch;
      i += 1;
      continue;
    }

    if (ch === '@' && clean.slice(i, i + 6).toLowerCase() === '@media') {
      const nextChar = clean[i + 6] ?? '';
      if (nextChar === '' || /\s|\(/.test(nextChar)) {
        const start = i + 6;
        let j = start;
        let innerQuote = null;
        while (j < clean.length) {
          const c = clean[j];
          if (innerQuote) {
            if (c === '\\' && j + 1 < clean.length) {
              j += 2;
              continue;
            }
            if (c === innerQuote) {
              innerQuote = null;
            }
            j += 1;
            continue;
          }
          if (c === '"' || c === "'") {
            innerQuote = c;
            j += 1;
            continue;
          }
          if (c === '{') {
            preludes.push(clean.slice(start, j).trim());
            break;
          }
          j += 1;
        }
        i = j + 1;
        continue;
      }
    }

    i += 1;
  }

  return preludes;
}

/** @type {import('eslint').Rule.RuleModule} */
export default {
  meta: {
    type: 'problem',
    docs: {
      description:
        'Bloqueia valores CSS brutos (px/rem em tipografia/espaçamento, inteiros em z-index) e @media de largura sem down()/up().',
    },
    schema: [],
    messages: {
      rawCssToken:
        "Valor CSS bruto em '{{property}}: {{value}}'. Use tokens do tema (theme.fontSize.*, theme.space(...) ou theme.zIndex.*).",
      rawMediaWidth:
        "Media query de largura literal '@media {{prelude}}' não é permitida. Use down() ou up() de styles/theme.",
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

        const { text, placeholders } = flattenTemplateLiteral(node.quasi);
        const exprByToken = new Map(placeholders.map((p) => [p.token, p.expression]));

        const declarations = scanCssDeclarations(text);
        for (const decl of declarations) {
          if (SPACING_OR_FONT_PROP_RE.test(decl.property)) {
            if (RAW_PX_REM_RE.test(decl.value)) {
              context.report({
                node,
                messageId: 'rawCssToken',
                data: { property: decl.property, value: decl.value },
              });
              continue;
            }

            const referenced = extractReferencedExpressions(decl.value, exprByToken);
            let reported = false;
            for (const expr of referenced) {
              const literals = [];
              collectReturnedLiterals(expr, literals);
              for (const lit of literals) {
                if (typeof lit === 'string' && RAW_PX_REM_TOKEN_RE.test(lit)) {
                  context.report({
                    node,
                    messageId: 'rawCssToken',
                    data: { property: decl.property, value: lit },
                  });
                  reported = true;
                  break;
                }
              }
              if (reported) {
                break;
              }
            }
            continue;
          }

          if (decl.property === 'z-index') {
            const trimmed = decl.value.trim();
            const lower = trimmed.toLowerCase();
            if (Z_INDEX_ALLOWED_LITERALS.has(lower)) {
              continue;
            }

            if (Z_INDEX_INT_RE.test(trimmed)) {
              context.report({
                node,
                messageId: 'rawCssToken',
                data: { property: 'z-index', value: trimmed },
              });
              continue;
            }

            const referenced = extractReferencedExpressions(decl.value, exprByToken);
            for (const expr of referenced) {
              const literals = [];
              collectReturnedLiterals(expr, literals);
              const badLit = literals.find((lit) => {
                if (typeof lit === 'number') {
                  return Number.isInteger(lit) && lit !== 0 && lit !== -1;
                }
                if (typeof lit === 'string') {
                  const s = lit.trim().toLowerCase();
                  return Z_INDEX_INT_RE.test(s) && !Z_INDEX_ALLOWED_LITERALS.has(s);
                }
                return false;
              });
              if (badLit !== undefined) {
                context.report({
                  node,
                  messageId: 'rawCssToken',
                  data: { property: 'z-index', value: String(badLit) },
                });
                break;
              }
            }
          }
        }

        const mediaPreludes = scanMediaPreludes(text);
        for (const prelude of mediaPreludes) {
          if (MEDIA_WIDTH_FEATURE_RE.test(prelude)) {
            context.report({
              node,
              messageId: 'rawMediaWidth',
              data: { prelude },
            });
          }
        }
      },
    };
  },
};
