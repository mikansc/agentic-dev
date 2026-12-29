import type { ReactElement } from 'react';
import { renderToString } from 'react-dom/server';
import { ServerStyleSheet, ThemeProvider } from 'styled-components';
import { render } from '@testing-library/react';
import { theme } from '../../styles/theme';
import { BulletList, CardGrid, PlainList } from './list';

/** Renderiza no servidor e devolve as tags `<style data-styled>` emitidas. */
function cssOf(ui: ReactElement) {
  const sheet = new ServerStyleSheet();
  try {
    renderToString(sheet.collectStyles(<ThemeProvider theme={theme}>{ui}</ThemeProvider>));
    return sheet.getStyleTags();
  } finally {
    sheet.seal();
  }
}

function renderWithTheme(ui: ReactElement) {
  return render(<ThemeProvider theme={theme}>{ui}</ThemeProvider>);
}

describe('PlainList primitive', () => {
  it('emits CSS inside style[data-styled] tags', () => {
    expect(cssOf(<PlainList><li>item</li></PlainList>)).toContain('data-styled');
  });

  it('keeps the ul semantics and accepts as="ol"', () => {
    const { container: unordered } = renderWithTheme(
      <PlainList>
        <li>item</li>
      </PlainList>,
    );
    expect(unordered.firstElementChild?.tagName).toBe('UL');

    const { container: ordered } = renderWithTheme(
      <PlainList as="ol">
        <li>item</li>
      </PlainList>,
    );
    expect(ordered.firstElementChild?.tagName).toBe('OL');
  });

  it('resets the native list and omits the gap when $gap is not provided', () => {
    const css = cssOf(<PlainList><li>item</li></PlainList>);
    expect(css).toContain('display:flex');
    expect(css).toContain('flex-direction:column');
    expect(css).toContain('list-style:none');
    expect(css).toContain('margin:0');
    expect(css).toContain('padding:0');
    expect(css).not.toContain('gap:');
  });

  it('translates $gap into theme.space steps', () => {
    expect(cssOf(<PlainList $gap={3}><li>item</li></PlainList>)).toContain('gap:12px');
    expect(cssOf(<PlainList $gap={0}><li>item</li></PlainList>)).toContain('gap:0px');
  });

  it('$divided draws separators only between items and adds no padding', () => {
    const css = cssOf(
      <PlainList $divided>
        <li>primeiro</li>
        <li>segundo</li>
      </PlainList>,
    );

    expect(css).toContain('border-top:1px solid #272f3a');
    // O reset nunca ganha padding implícito: separar é só uma linha entre itens.
    expect(css).not.toMatch(/padding:(?:[1-9]\d*px|[1-9]\d*rem)/);
    // O primeiro item não tem irmão anterior, então o separador não o alcança.
    expect(css).toMatch(/li\+li\{border-top:1px solid/);
  });

  it('$bordered adds the panel outline and radius', () => {
    const css = cssOf(<PlainList $bordered><li>item</li></PlainList>);
    expect(css).toContain('border:1px solid #272f3a');
    expect(css).toContain('border-radius:10px');
  });

  it('$inline lays the items out in a row', () => {
    expect(cssOf(<PlainList $inline><li>item</li></PlainList>)).toContain('flex-direction:row');
  });

  it('$bullets restores the native list markers', () => {
    expect(cssOf(<PlainList $bullets><li>item</li></PlainList>)).toContain('list-style:revert');
  });

  it('$maxHeight accepts pixels and CSS strings, scrolling vertically', () => {
    const numeric = cssOf(<PlainList $maxHeight={240}><li>item</li></PlainList>);
    expect(numeric).toContain('max-height:240px');
    expect(numeric).toContain('overflow-y:auto');

    expect(cssOf(<PlainList $maxHeight="50vh"><li>item</li></PlainList>)).toContain('max-height:50vh');
  });

  it('does not leak the $ props to the DOM', () => {
    const { container } = renderWithTheme(
      <PlainList $gap={2} $divided $bordered $inline $bullets $maxHeight={240}>
        <li>item</li>
      </PlainList>,
    );
    const list = container.firstElementChild as HTMLElement;
    expect(list.tagName).toBe('UL');
    expect(list).not.toHaveAttribute('$gap');
    expect(list).not.toHaveAttribute('$divided');
    expect(list).not.toHaveAttribute('$bordered');
    expect(list).not.toHaveAttribute('$inline');
    expect(list).not.toHaveAttribute('$bullets');
    expect(list).not.toHaveAttribute('$maxHeight');
  });
});

describe('CardGrid primitive', () => {
  it('keeps the ul semantics and accepts as="ol"', () => {
    const { container: unordered } = renderWithTheme(
      <CardGrid>
        <li>item</li>
      </CardGrid>,
    );
    expect(unordered.firstElementChild?.tagName).toBe('UL');

    const { container: ordered } = renderWithTheme(
      <CardGrid as="ol">
        <li>item</li>
      </CardGrid>,
    );
    expect(ordered.firstElementChild?.tagName).toBe('OL');
  });

  it('lays out three columns on desktop, two at xl and one at md', () => {
    const css = cssOf(
      <CardGrid>
        <li>item</li>
      </CardGrid>,
    );
    expect(css).toContain('display:grid');
    expect(css).toContain('grid-template-columns:repeat(3, minmax(0, 1fr))');
    expect(css).toContain('@media (max-width: 1100px)');
    expect(css).toContain('grid-template-columns:repeat(2, minmax(0, 1fr))');
    expect(css).toContain('@media (max-width: 720px)');
    expect(css).toContain('grid-template-columns:minmax(0, 1fr)');
    expect(css).toContain('gap:12px');
  });

  it('translates $gap into theme.space steps', () => {
    expect(cssOf(<CardGrid $gap={2}><li>item</li></CardGrid>)).toContain('gap:8px');
    expect(cssOf(<CardGrid $gap={0}><li>item</li></CardGrid>)).toContain('gap:0px');
  });

  it('switches to a vertical flex list when $view="list"', () => {
    const css = cssOf(
      <CardGrid $view="list" $gap={2}>
        <li>item</li>
      </CardGrid>,
    );
    expect(css).toContain('display:flex');
    expect(css).toContain('flex-direction:column');
    expect(css).toContain('gap:8px');
    expect(css).not.toContain('display:grid');
  });

  it('does not leak the $ props to the DOM', () => {
    const { container } = renderWithTheme(
      <CardGrid $view="list" $gap={2} $divided $bordered>
        <li>item</li>
      </CardGrid>,
    );
    const list = container.firstElementChild as HTMLElement;
    expect(list.tagName).toBe('UL');
    expect(list).not.toHaveAttribute('$view');
    expect(list).not.toHaveAttribute('$gap');
    expect(list).not.toHaveAttribute('$divided');
    expect(list).not.toHaveAttribute('$bordered');
  });
});

describe('BulletList primitive', () => {
  it('keeps the ul semantics and accepts as="ol"', () => {
    const { container: unordered } = renderWithTheme(
      <BulletList>
        <li>item</li>
      </BulletList>,
    );
    expect(unordered.firstElementChild?.tagName).toBe('UL');

    const { container: ordered } = renderWithTheme(
      <BulletList as="ol">
        <li>item</li>
      </BulletList>,
    );
    expect(ordered.firstElementChild?.tagName).toBe('OL');
  });

  it('keeps native markers inside the container with an explicit indent', () => {
    const css = cssOf(<BulletList><li>item</li></BulletList>);
    expect(css).toContain('display:flex');
    expect(css).toContain('flex-direction:column');
    expect(css).toContain('list-style:revert');
    expect(css).toContain('list-style-position:outside');
    expect(css).toContain('margin:0');
    expect(css).toContain('padding-left:16px');
  });

  it('translates $gap into theme.space steps and omits it by default', () => {
    expect(cssOf(<BulletList $gap={2}><li>item</li></BulletList>)).toContain('gap:8px');
    expect(cssOf(<BulletList><li>item</li></BulletList>)).not.toContain('gap:');
  });

  it('$tone reuses the Text tone map and inherits when omitted', () => {
    expect(cssOf(<BulletList $tone="muted"><li>item</li></BulletList>)).toContain('color:#8b95a5');
    expect(cssOf(<BulletList $tone="default"><li>item</li></BulletList>)).toContain('color:#e6e9ef');
    expect(cssOf(<BulletList $tone="danger"><li>item</li></BulletList>)).toContain('color:#ef5f5f');
    expect(cssOf(<BulletList><li>item</li></BulletList>)).not.toContain('color:');
  });

  it('does not leak the $ props to the DOM', () => {
    const { container } = renderWithTheme(
      <BulletList $gap={2} $tone="muted">
        <li>item</li>
      </BulletList>,
    );
    const list = container.firstElementChild as HTMLElement;
    expect(list.tagName).toBe('UL');
    expect(list).not.toHaveAttribute('$gap');
    expect(list).not.toHaveAttribute('$tone');
  });
});
