import { describe, expect, it } from 'vitest';
import { parse } from '@typescript-eslint/parser';
import {
  classifyStyledTag,
  collectStyledImports,
  flattenTemplateLiteral,
  getStyledHtmlTag,
  isStyledBaseExpression,
  scanCssDeclarations,
  scanRootCssDeclarations,
  stripCssComments,
} from './styled-template.js';

function parseProgram(code) {
  return parse(code, {
    ecmaVersion: 'latest',
    sourceType: 'module',
    ecmaFeatures: { jsx: true },
  });
}

describe('styled-template utils', () => {
  it('collects default, css, and createGlobalStyle imports from styled-components', () => {
    const ast = parseProgram(`
      import styled, { css, createGlobalStyle as Global, type DefaultTheme } from 'styled-components';
      import other from 'other-lib';
    `);
    const imports = collectStyledImports(ast);
    expect([...imports.styledNames]).toEqual(['styled']);
    expect([...imports.cssNames]).toEqual(['css']);
    expect([...imports.globalStyleNames]).toEqual(['Global']);
  });

  it('classifies styled.tag, styled(Comp), .attrs(), .withConfig(), css, and createGlobalStyle', () => {
    const ast = parseProgram(`
      import sc, { css, createGlobalStyle } from 'styled-components';
      const A = sc.div\`color: red;\`;
      const B = sc(Button).attrs({ type: 'button' }).withConfig({ displayName: 'B' })\`padding: 4px;\`;
      const C = css\`margin: 0;\`;
      const D = createGlobalStyle\`body { margin: 0; }\`;
      const E = otherTag\`nope\`;
    `);
    const imports = collectStyledImports(ast);
    const tags = ast.body
      .slice(1)
      .map((stmt) => classifyStyledTag(stmt.declarations[0].init.tag, imports));

    expect(tags).toEqual(['styled', 'styled', 'css', 'createGlobalStyle', null]);
    expect(isStyledBaseExpression(ast.body[2].declarations[0].init.tag, imports)).toBe(true);
    expect(isStyledBaseExpression(ast.body[5].declarations[0].init.tag, imports)).toBe(false);
  });

  it('flattens template literals with indexed placeholders', () => {
    const ast = parseProgram('const A = styled.div`color: ${p => p.color}; gap: ${gap}px;`;');
    const quasi = ast.body[0].declarations[0].init.quasi;
    const { text, placeholders } = flattenTemplateLiteral(quasi);

    expect(text).toBe('color: __EXPR_0__; gap: __EXPR_1__px;');
    expect(placeholders).toHaveLength(2);
    expect(placeholders[0].token).toBe('__EXPR_0__');
    expect(placeholders[1].token).toBe('__EXPR_1__');
  });

  it('strips CSS and stylis comments without shifting line counts or URLs', () => {
    const input = [
      '/* box-shadow: 0 0 0; */',
      'background: url(https://example.com/a.png);',
      '// backdrop-filter: blur(4px);',
      'color: red;',
    ].join('\n');

    const stripped = stripCssComments(input);
    expect(stripped.split('\n')).toHaveLength(4);
    expect(stripped).not.toContain('box-shadow');
    expect(stripped).not.toContain('backdrop-filter');
    expect(stripped).toContain('url(https://example.com/a.png)');
    expect(stripped).toContain('color: red;');
  });

  it('scans nested CSS declarations across media queries and selectors', () => {
    const css = `
      padding: 8px;
      /* box-shadow: 0 2px 4px #000; */
      &:hover {
        box-shadow: 0 2px 4px rgba(0, 0, 0, 0.2);
      }
      @media (max-width: 600px) {
        background-image: linear-gradient(90deg, #000, #fff);
        backdrop-filter: blur(8px);
      }
    `;
    const decls = scanCssDeclarations(css);
    expect(decls.map((d) => d.property)).toEqual([
      'padding',
      'box-shadow',
      'background-image',
      'backdrop-filter',
    ]);
    expect(decls[2].value).toBe('linear-gradient(90deg, #000, #fff)');
  });

  it('extracts HTML tag only for styled.<tag> and chained helpers, returning null for styled(Comp)', () => {
    const ast = parseProgram(`
      import sc from 'styled-components';
      const A = sc.div\`display: flex;\`;
      const B = sc.Section.attrs({ role: 'region' }).withConfig({ displayName: 'B' })\`gap: 8px;\`;
      const C = sc(Stack)\`padding: 4px;\`;
      const D = other.div\`color: red;\`;
    `);
    const imports = collectStyledImports(ast);
    const tags = ast.body
      .slice(1)
      .map((stmt) => getStyledHtmlTag(stmt.declarations[0].init.tag, imports));

    expect(tags).toEqual(['div', 'section', null, null]);
  });

  it('scans only root-level CSS declarations when using scanRootCssDeclarations', () => {
    const css = `
      display: flex;
      div:hover {
        color: red;
        font-size: 12px;
      }
      @media (max-width: 600px) {
        padding: 8px;
      }
      gap: 8px;
    `;
    const decls = scanRootCssDeclarations(css);
    expect(decls.map((d) => [d.property, d.value])).toEqual([
      ['display', 'flex'],
      ['gap', '8px'],
    ]);
  });

  it('scans declarations prefixed by interpolation placeholders without semicolons', () => {
    const css = [
      '__EXPR_0__',
      '  display: flex;',
      '  gap: 8px;',
      '  color: red;',
      '  __EXPR_1__',
      '  padding: 12px;',
    ].join('\n');

    const decls = scanCssDeclarations(css);
    expect(decls.map((d) => [d.property, d.value])).toEqual([
      ['display', 'flex'],
      ['gap', '8px'],
      ['color', 'red'],
      ['padding', '12px'],
    ]);

    expect(css.slice(decls[0].start, decls[0].end)).toBe('display: flex');
    expect(css.slice(decls[3].start, decls[3].end)).toBe('padding: 12px');
  });

  it('handles multiple interpolation placeholders and ignores placeholder-only statements', () => {
    const css = '__EXPR_0__ __EXPR_1__\n  gap: 8px;\n__EXPR_2__;\n__EXPR_3__';
    const decls = scanCssDeclarations(css);

    expect(decls.map((d) => [d.property, d.value])).toEqual([['gap', '8px']]);
    expect(css.slice(decls[0].start, decls[0].end)).toBe('gap: 8px');
  });

  it('does not count interpolation before pseudo-selectors or nested blocks as a property', () => {
    const css = `
      __EXPR_0__
      &:hover {
        color: red;
      }
      __EXPR_1__
      &[data-active] {
        gap: 8px;
      }
    `;
    const decls = scanCssDeclarations(css);

    expect(decls.map((d) => d.property)).toEqual(['color', 'gap']);
  });
});
