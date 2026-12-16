/**
 * Utilitários compartilhados para reconhecimento de template literals do
 * `styled-components` e varredura leve de declarações CSS.
 */

/**
 * Coleta os identificadores locais importados de `styled-components`.
 *
 * @param {import('estree').Program} programNode
 * @returns {{ styledNames: Set<string>, cssNames: Set<string>, globalStyleNames: Set<string> }}
 */
export function collectStyledImports(programNode) {
  const styledNames = new Set();
  const cssNames = new Set();
  const globalStyleNames = new Set();

  if (!programNode || !Array.isArray(programNode.body)) {
    return { styledNames, cssNames, globalStyleNames };
  }

  for (const statement of programNode.body) {
    if (
      statement.type !== 'ImportDeclaration' ||
      statement.importKind === 'type' ||
      statement.source?.value !== 'styled-components'
    ) {
      continue;
    }

    for (const specifier of statement.specifiers) {
      if (specifier.importKind === 'type') {
        continue;
      }

      if (specifier.type === 'ImportDefaultSpecifier') {
        styledNames.add(specifier.local.name);
      } else if (specifier.type === 'ImportSpecifier') {
        const importedName =
          specifier.imported.type === 'Identifier'
            ? specifier.imported.name
            : specifier.imported.value;
        if (importedName === 'default') {
          styledNames.add(specifier.local.name);
        } else if (importedName === 'css') {
          cssNames.add(specifier.local.name);
        } else if (importedName === 'createGlobalStyle') {
          globalStyleNames.add(specifier.local.name);
        }
      }
    }
  }

  return { styledNames, cssNames, globalStyleNames };
}

/**
 * Verifica se uma expressão representa um factory `styled.tag`, `styled(Comp)`
 * ou encadeamento `.attrs(...)` / `.withConfig(...)`.
 *
 * @param {import('estree').Expression | null | undefined} expr
 * @param {{ styledNames: Set<string> }} imports
 * @returns {boolean}
 */
export function isStyledBaseExpression(expr, imports) {
  if (!expr) {
    return false;
  }

  if (expr.type === 'MemberExpression') {
    return (
      expr.object.type === 'Identifier' &&
      imports.styledNames.has(expr.object.name)
    );
  }

  if (expr.type === 'CallExpression') {
    if (
      expr.callee.type === 'Identifier' &&
      imports.styledNames.has(expr.callee.name)
    ) {
      return true;
    }

    if (
      expr.callee.type === 'MemberExpression' &&
      expr.callee.property.type === 'Identifier' &&
      (expr.callee.property.name === 'attrs' ||
        expr.callee.property.name === 'withConfig' ||
        expr.callee.property.name === 'shouldForwardProp')
    ) {
      return isStyledBaseExpression(expr.callee.object, imports);
    }
  }

  return false;
}

const HELPER_CHAIN_METHODS = new Set(['attrs', 'withConfig', 'shouldForwardProp']);

/**
 * Retorna o nome da tag HTML quando a expressão é `styled.<tag>` (incluindo
 * `.attrs(...)`, `.withConfig(...)` e `.shouldForwardProp(...)`), ou `null`
 * para `styled(Component)` e outras expressões.
 *
 * @param {import('estree').Expression | null | undefined} expr
 * @param {{ styledNames: Set<string> }} imports
 * @returns {string | null}
 */
export function getStyledHtmlTag(expr, imports) {
  if (!expr) {
    return null;
  }

  if (expr.type === 'MemberExpression') {
    if (
      !expr.computed &&
      expr.object.type === 'Identifier' &&
      imports.styledNames.has(expr.object.name) &&
      expr.property.type === 'Identifier'
    ) {
      return expr.property.name.toLowerCase();
    }
    return null;
  }

  if (
    expr.type === 'CallExpression' &&
    expr.callee.type === 'MemberExpression' &&
    expr.callee.property.type === 'Identifier' &&
    HELPER_CHAIN_METHODS.has(expr.callee.property.name)
  ) {
    return getStyledHtmlTag(expr.callee.object, imports);
  }

  return null;
}

/**
 * Classifica a tag de um `TaggedTemplateExpression` do `styled-components`.
 *
 * @param {import('estree').Expression} tag
 * @param {{ styledNames: Set<string>, cssNames: Set<string>, globalStyleNames: Set<string> }} imports
 * @returns {'styled' | 'css' | 'createGlobalStyle' | null}
 */
export function classifyStyledTag(tag, imports) {
  if (!tag) {
    return null;
  }

  if (isStyledBaseExpression(tag, imports)) {
    return 'styled';
  }

  if (tag.type === 'Identifier') {
    if (imports.cssNames.has(tag.name)) {
      return 'css';
    }
    if (imports.globalStyleNames.has(tag.name)) {
      return 'createGlobalStyle';
    }
  }

  return null;
}

/**
 * Achata um `TemplateLiteral`, substituindo cada `${expr}` por `__EXPR_<i >__`
 * para manter sintaxe CSS válida durante a varredura e preservar o mapeamento
 * aproximado para o nó de origem.
 *
 * @param {import('estree').TemplateLiteral} quasi
 * @returns {{ text: string, placeholders: Array<{ token: string, index: number, expression: import('estree').Expression }> }}
 */
export function flattenTemplateLiteral(quasi) {
  const placeholders = [];
  let text = '';

  for (let i = 0; i < quasi.quasis.length; i += 1) {
    text += quasi.quasis[i].value.raw;
    if (i < quasi.expressions.length) {
      const token = `__EXPR_${i}__`;
      placeholders.push({
        token,
        index: i,
        expression: quasi.expressions[i],
      });
      text += token;
    }
  }

  return { text, placeholders };
}

/**
 * Substitui comentários CSS (`/* ... *\/`) e comentários de linha do stylis (`// ...`)
 * por espaços, preservando quebras de linha e índices de caracteres.
 *
 * @param {string} cssText
 * @returns {string}
 */
export function stripCssComments(cssText) {
  let result = '';
  let i = 0;
  let quote = null;

  while (i < cssText.length) {
    const ch = cssText[i];
    const next = cssText[i + 1];

    if (quote) {
      result += ch;
      if (ch === '\\' && i + 1 < cssText.length) {
        result += next;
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
      result += ch;
      i += 1;
      continue;
    }

    if (ch === '/' && next === '*') {
      result += '  ';
      i += 2;
      while (i < cssText.length) {
        if (cssText[i] === '*' && cssText[i + 1] === '/') {
          result += '  ';
          i += 2;
          break;
        }
        result += cssText[i] === '\n' ? '\n' : ' ';
        i += 1;
      }
      continue;
    }

    // Comentário de linha do stylis (`// ...`), evitando URLs (`https://...`).
    const prev = i > 0 ? cssText[i - 1] : '\n';
    if (ch === '/' && next === '/' && (prev === '\n' || prev === '\r' || prev === ' ' || prev === '\t' || prev === ';' || prev === '{')) {
      while (i < cssText.length && cssText[i] !== '\n') {
        result += ' ';
        i += 1;
      }
      continue;
    }

    result += ch;
    i += 1;
  }

  return result;
}

/**
 * Extrai declarações CSS `propriedade: valor` de um texto CSS achatado,
 * respeitando blocos aninhados (`&:hover { ... }`, `@media { ... }`), parênteses e strings.
 *
 * @param {string} rawCssText
 * @param {{ rootOnly?: boolean }} [options]
 * @returns {Array<{ property: string, value: string, start: number, end: number }>}
 */
export function scanCssDeclarations(rawCssText, options = {}) {
  const { rootOnly = false } = options;
  const clean = stripCssComments(rawCssText);
  const declarations = [];

  let statementStart = 0;
  let parenDepth = 0;
  let braceDepth = 0;
  let quote = null;

  const flushStatement = (endIdx) => {
    const slice = clean.slice(statementStart, endIdx);
    const trimmed = slice.trim();
    statementStart = endIdx + 1;

    if (!trimmed || trimmed.startsWith('@')) {
      return;
    }

    // Interpolações sem `;` anterior podem prefixar a declaração como
    // `__EXPR_0__` + whitespace; remove apenas esse prefixo composto por
    // placeholders para não descartar a declaração CSS seguinte.
    const interpolationPrefix = trimmed.match(/^(?:__EXPR_\d+__\s*)+/);
    const normalized = interpolationPrefix
      ? trimmed.slice(interpolationPrefix[0].length)
      : trimmed;

    if (!normalized || normalized.startsWith('@')) {
      return;
    }

    const colonIndex = normalized.indexOf(':');
    if (colonIndex === -1) {
      return;
    }

    const rawProp = normalized.slice(0, colonIndex).trim();
    const rawVal = normalized.slice(colonIndex + 1).trim();

    // Ignora pseudo-classes/seletores com `:` sem valor ou nomes inválidos de propriedade.
    if (!rawProp || !rawVal || !/^[a-zA-Z_-][a-zA-Z0-9_-]*$/.test(rawProp)) {
      return;
    }

    const leadingWs = slice.length - slice.trimStart().length;
    const trailingWs = slice.length - slice.trimEnd().length;
    const prefixLength = interpolationPrefix ? interpolationPrefix[0].length : 0;

    declarations.push({
      property: rawProp.toLowerCase(),
      value: rawVal,
      start: endIdx - slice.length + leadingWs + prefixLength,
      end: endIdx - trailingWs,
    });
  };

  for (let i = 0; i < clean.length; i += 1) {
    const ch = clean[i];

    if (quote) {
      if (ch === '\\' && i + 1 < clean.length) {
        i += 1;
        continue;
      }
      if (ch === quote) {
        quote = null;
      }
      continue;
    }

    if (ch === '"' || ch === "'") {
      quote = ch;
      continue;
    }

    if (ch === '(') {
      parenDepth += 1;
      continue;
    }

    if (ch === ')') {
      parenDepth = Math.max(0, parenDepth - 1);
      continue;
    }

    if (parenDepth === 0) {
      if (ch === '{') {
        if (rootOnly) {
          statementStart = i + 1;
        } else {
          flushStatement(i);
        }
        braceDepth += 1;
        continue;
      }

      if (ch === '}') {
        if (!rootOnly || braceDepth === 0) {
          flushStatement(i);
        } else {
          statementStart = i + 1;
        }
        braceDepth = Math.max(0, braceDepth - 1);
        continue;
      }

      if (ch === ';') {
        if (!rootOnly || braceDepth === 0) {
          flushStatement(i);
        } else {
          statementStart = i + 1;
        }
      }
    }
  }

  if (statementStart < clean.length && (!rootOnly || braceDepth === 0)) {
    flushStatement(clean.length);
  }

  return declarations;
}

/**
 * Extrai apenas declarações CSS no escopo raiz (`braceDepth === 0`),
 * ignorando declarações dentro de seletores filhos ou `@media`.
 *
 * @param {string} rawCssText
 * @returns {Array<{ property: string, value: string, start: number, end: number }>}
 */
export function scanRootCssDeclarations(rawCssText) {
  return scanCssDeclarations(rawCssText, { rootOnly: true });
}
