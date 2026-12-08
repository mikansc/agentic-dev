import type { ReactElement } from 'react';
import { renderToString } from 'react-dom/server';
import { ServerStyleSheet, ThemeProvider } from 'styled-components';
import { render } from '@testing-library/react';
import { theme } from '../../styles/theme';
import { ErrorText, Muted } from './typography';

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

describe('typography primitives', () => {
  it('Muted is a 12px span in the muted text color', () => {
    const css = cssOf(<Muted>secundário</Muted>);
    expect(css).toContain('color:#8b95a5');
    expect(css).toContain('font-size:12px');

    const { container } = renderWithTheme(<Muted>secundário</Muted>);
    expect(container.firstElementChild?.tagName).toBe('SPAN');
  });

  it('ErrorText is a 13px danger paragraph with no margin', () => {
    const css = cssOf(<ErrorText>falhou</ErrorText>);
    expect(css).toContain('color:#ef5f5f');
    expect(css).toContain('font-size:13px');
    expect(css).toContain('margin:0');

    const { container } = renderWithTheme(<ErrorText>falhou</ErrorText>);
    expect(container.firstElementChild?.tagName).toBe('P');
  });
});
