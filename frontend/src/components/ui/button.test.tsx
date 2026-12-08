import type { ReactElement } from 'react';
import { renderToString } from 'react-dom/server';
import { ServerStyleSheet, ThemeProvider } from 'styled-components';
import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { vi } from 'vitest';
import { theme } from '../../styles/theme';
import { Button } from './button';

function cssOf(ui: ReactElement) {
  const sheet = new ServerStyleSheet();
  try {
    renderToString(sheet.collectStyles(<ThemeProvider theme={theme}>{ui}</ThemeProvider>));
    return sheet.getStyleTags();
  } finally {
    sheet.seal();
  }
}

describe('Button', () => {
  it('defaults to the raised surface style', () => {
    const css = cssOf(<Button>Salvar</Button>);
    expect(css).toContain('background:#1c222b');
    expect(css).toContain('border:1px solid #272f3a');
    expect(css).toContain('transition:border-color 150ms ease,background 150ms ease');
  });

  it('primary variant uses onPrimary for the text color', () => {
    const css = cssOf(<Button $variant="primary">Salvar</Button>);
    expect(css).toContain('background:#6c8cff');
    expect(css).toContain('color:#0d1015');
    expect(css).toContain('font-weight:600');
  });

  it('ghost and danger variants keep their previous colors', () => {
    const ghost = cssOf(<Button $variant="ghost">Cancelar</Button>);
    expect(ghost).toContain('background:transparent');
    expect(ghost).toContain('color:#8b95a5');

    const danger = cssOf(<Button $variant="danger">Excluir</Button>);
    expect(danger).toContain('color:#ef5f5f');
  });

  it('does not forward $variant to the DOM and still fires clicks', async () => {
    const onClick = vi.fn();
    render(
      <ThemeProvider theme={theme}>
        <Button $variant="primary" onClick={onClick}>
          Salvar
        </Button>
      </ThemeProvider>,
    );
    const button = screen.getByRole('button', { name: 'Salvar' });
    expect(button).not.toHaveAttribute('$variant');
    await userEvent.click(button);
    expect(onClick).toHaveBeenCalledTimes(1);
  });
});
