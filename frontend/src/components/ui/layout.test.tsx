import type { ReactElement } from 'react';
import { renderToString } from 'react-dom/server';
import { ServerStyleSheet, ThemeProvider } from 'styled-components';
import { render } from '@testing-library/react';
import { theme } from '../../styles/theme';
import { Panel, Row } from './layout';

/** Renders the component server-side and returns the CSS rules styled-components emitted. */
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

describe('layout primitives', () => {
  it('Row is a wrapping flex row with an 8px default gap', () => {
    const css = cssOf(<Row>conteúdo</Row>);
    expect(css).toContain('display:flex');
    expect(css).toContain('align-items:center');
    expect(css).toContain('gap:8px');
    expect(css).toContain('justify-content:flex-start');
    expect(css).toContain('flex-wrap:wrap');
  });

  it('Row forwards $gap and $justify as styles, not DOM attributes', () => {
    const css = cssOf(<Row $gap={3} $justify="space-between">conteúdo</Row>);
    expect(css).toContain('gap:12px');
    expect(css).toContain('justify-content:space-between');

    const { container } = renderWithTheme(<Row $gap={3}>conteúdo</Row>);
    const row = container.firstElementChild as HTMLElement;
    expect(row.tagName).toBe('DIV');
    expect(row).not.toHaveAttribute('$gap');
  });

  it('Panel renders a surface section with border and 16px padding', () => {
    const css = cssOf(<Panel>painel</Panel>);
    expect(css).toContain('background:#151a21');
    expect(css).toContain('border:1px solid #272f3a');
    expect(css).toContain('border-radius:10px');
    expect(css).toContain('padding:16px');

    const { container } = renderWithTheme(<Panel>painel</Panel>);
    expect(container.firstElementChild?.tagName).toBe('SECTION');
  });
});
