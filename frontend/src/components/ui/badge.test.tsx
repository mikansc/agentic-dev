import type { ReactElement } from 'react';
import { renderToString } from 'react-dom/server';
import { render, screen } from '@testing-library/react';
import { ServerStyleSheet, ThemeProvider } from 'styled-components';
import { theme } from '../../styles/theme';
import { StatusDotBadge, type StatusTone } from './badge';

function cssOf(ui: ReactElement) {
  const sheet = new ServerStyleSheet();
  try {
    renderToString(sheet.collectStyles(<ThemeProvider theme={theme}>{ui}</ThemeProvider>));
    return sheet.getStyleTags();
  } finally {
    sheet.seal();
  }
}

const themed = (ui: ReactElement) => <ThemeProvider theme={theme}>{ui}</ThemeProvider>;

describe('StatusDotBadge', () => {
  it('renders the label and defaults to the neutral tone', () => {
    render(themed(<StatusDotBadge>Executando</StatusDotBadge>));

    expect(screen.getByText('Executando')).toBeInTheDocument();
    expect(cssOf(<StatusDotBadge>Executando</StatusDotBadge>)).toContain('color:#8b95a5');
  });

  it.each<{ tone: StatusTone; color: string }>([
    { tone: 'neutral', color: '#8b95a5' },
    { tone: 'info', color: '#4fb3d9' },
    { tone: 'success', color: '#3fbf7f' },
    { tone: 'warning', color: '#e3a940' },
    { tone: 'danger', color: '#ef5f5f' },
  ])('applies the $tone=$tone semantic color', ({ tone, color }) => {
    const css = cssOf(<StatusDotBadge $tone={tone}>Estado</StatusDotBadge>);

    expect(css).toContain(`color:${color}`);
    expect(css).toContain('background:currentColor');
  });

  it('keeps the dot at 7px by default and clamps $dotSize between 7px and 8px', () => {
    expect(cssOf(<StatusDotBadge>Padrão</StatusDotBadge>)).toContain('width:7px');

    const small = cssOf(<StatusDotBadge $dotSize={3}>Pequeno</StatusDotBadge>);
    expect(small).toContain('width:7px');
    expect(small).not.toContain('width:3px');

    const large = cssOf(<StatusDotBadge $dotSize={12}>Grande</StatusDotBadge>);
    expect(large).toContain('width:8px');
    expect(large).not.toContain('width:12px');
  });

  it('only animates when $pulse is enabled', () => {
    const idle = cssOf(<StatusDotBadge>Parado</StatusDotBadge>);
    expect(idle).not.toContain('1.2s ease-in-out infinite');

    const pulsing = cssOf(<StatusDotBadge $pulse>Executando</StatusDotBadge>);
    expect(pulsing).toContain('1.2s ease-in-out infinite');
  });

  it('neutralizes the pulse under prefers-reduced-motion', () => {
    const css = cssOf(<StatusDotBadge $pulse>Executando</StatusDotBadge>);

    expect(css).toContain('prefers-reduced-motion: reduce');
    expect(css).toMatch(/@media \(prefers-reduced-motion: reduce\)\{[^}]*animation:none/);
  });

  it('does not leak the style props to the DOM', () => {
    render(
      themed(
        <StatusDotBadge data-testid="selo" $tone="danger" $pulse $dotSize={8}>
          Falhou
        </StatusDotBadge>,
      ),
    );

    const badge = screen.getByTestId('selo');
    expect(badge).not.toHaveAttribute('$tone');
    expect(badge).not.toHaveAttribute('$pulse');
    expect(badge).not.toHaveAttribute('$dotSize');
  });
});
