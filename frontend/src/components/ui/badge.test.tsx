import type { ReactElement } from 'react';
import { renderToString } from 'react-dom/server';
import { render, screen } from '@testing-library/react';
import { ServerStyleSheet, ThemeProvider } from 'styled-components';
import { theme } from '../../styles/theme';
import { AgentTagBadge, Badge, StatusDotBadge, type AgentTagColor, type BadgeTone, type StatusTone } from './badge';
import { setupUser } from '../../test/utils';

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

describe('Badge', () => {
  it('uses pill radius with the neutral subtle tone and sm size by default', () => {
    const css = cssOf(<Badge>etiqueta</Badge>);

    expect(css).toContain('border-radius:999px');
    expect(css).toContain('background:#1c222b');
    expect(css).toContain('border:1px solid #272f3a');
    expect(css).toContain('color:#8b95a5');
    expect(css).toContain('font-size:11px');
    expect(css).toContain('padding:2px 8px');
  });

  it.each<{ tone: BadgeTone; color: string; background: string }>([
    { tone: 'neutral', color: '#8b95a5', background: '#1c222b' },
    { tone: 'primary', color: '#6c8cff', background: 'rgba(108, 140, 255, 0.14)' },
    { tone: 'info', color: '#4fb3d9', background: 'rgba(79, 179, 217, 0.14)' },
    { tone: 'success', color: '#3fbf7f', background: 'rgba(63, 191, 127, 0.14)' },
    { tone: 'warning', color: '#e3a940', background: 'rgba(227, 169, 64, 0.14)' },
    { tone: 'danger', color: '#ef5f5f', background: 'rgba(239, 95, 95, 0.14)' },
  ])('applies the $tone=$tone tint and text color', ({ tone, color, background }) => {
    const css = cssOf(<Badge $tone={tone}>etiqueta</Badge>);

    expect(css).toContain(`color:${color}`);
    expect(css).toContain(`background:${background}`);
  });

  it('renders the outline variant with a transparent background and tonal border', () => {
    const css = cssOf(
      <Badge $tone="info" $variant="outline">
        canal
      </Badge>,
    );

    expect(css).toContain('background:transparent');
    expect(css).toContain('border:1px solid #4fb3d9');
    expect(css).toContain('color:#4fb3d9');
  });

  it('switches the typography to monospace with $mono', () => {
    const css = cssOf(<Badge $mono>SPEC-7</Badge>);

    expect(css).toContain("font-family:'JetBrains Mono','SF Mono',Menlo,monospace");
  });

  it('uses the md size scale on demand', () => {
    const css = cssOf(<Badge $size="md">etiqueta</Badge>);

    expect(css).toContain('font-size:12px');
    expect(css).toContain('padding:3px 10px');
  });

  it('does not render a dot by default', () => {
    expect(cssOf(<Badge>etiqueta</Badge>)).not.toContain("content:''");
  });

  it('renders a 7px currentColor dot in every tone and size, reusing the pill gap', () => {
    for (const tone of ['neutral', 'primary', 'info', 'success', 'warning', 'danger'] as const) {
      for (const size of ['sm', 'md'] as const) {
        const css = cssOf(
          <Badge $dot $tone={tone} $size={size}>
            conectado
          </Badge>,
        );
        expect(css).toContain("content:''");
        expect(css).toContain('width:7px');
        expect(css).toContain('height:7px');
        expect(css).toContain('background:currentColor');
        expect(css).toContain(size === 'md' ? 'gap:6px' : 'gap:4px');
      }
    }
  });

  it('only animates the dot with $dot and $pulse, neutralizing it under reduced motion', () => {
    expect(cssOf(<Badge $dot>Parado</Badge>)).not.toContain('1.2s ease-in-out infinite');
    expect(cssOf(<Badge $pulse>Sem ponto</Badge>)).not.toContain('1.2s ease-in-out infinite');

    const pulsing = cssOf(
      <Badge $dot $pulse>
        Executando
      </Badge>,
    );
    expect(pulsing).toContain('1.2s ease-in-out infinite');
    expect(pulsing).toContain('prefers-reduced-motion: reduce');
    expect(pulsing).toMatch(/@media \(prefers-reduced-motion: reduce\)\{[^}]*animation:none/);
  });

  it('renders an accessible pt-BR remove button and reports the removal', async () => {
    const user = setupUser();
    const onRemove = vi.fn();
    render(themed(<Badge onRemove={onRemove}>filtro</Badge>));

    const remove = screen.getByRole('button', { name: 'Remover' });
    await user.click(remove);

    expect(onRemove).toHaveBeenCalledTimes(1);
  });

  it('accepts a custom remove label and does not render the button without onRemove', () => {
    const first = render(
      themed(
        <Badge onRemove={() => {}} removeLabel="Remover filtro">
          filtro
        </Badge>,
      ),
    );
    expect(screen.getByRole('button', { name: 'Remover filtro' })).toBeInTheDocument();
    first.unmount();

    const empty = render(themed(<Badge>filtro</Badge>));
    expect(empty.container.querySelector('button')).toBeNull();
  });

  it('does not bubble the removal click to a clickable badge', async () => {
    const user = setupUser();
    const onClick = vi.fn();
    const onRemove = vi.fn();
    render(
      themed(
        <Badge onClick={onClick} onRemove={onRemove}>
          filtro
        </Badge>,
      ),
    );

    await user.click(screen.getByRole('button', { name: 'Remover' }));

    expect(onRemove).toHaveBeenCalledTimes(1);
    expect(onClick).not.toHaveBeenCalled();
  });

  it('does not leak the style props or removal handler to the DOM', () => {
    render(
      themed(
        <Badge
          data-testid="selo"
          $tone="danger"
          $variant="outline"
          $mono
          $size="md"
          $dot
          $pulse
          onRemove={() => {}}
        >
          filtro
        </Badge>,
      ),
    );

    const badge = screen.getByTestId('selo');
    expect(badge).not.toHaveAttribute('$tone');
    expect(badge).not.toHaveAttribute('$variant');
    expect(badge).not.toHaveAttribute('$mono');
    expect(badge).not.toHaveAttribute('$size');
    expect(badge).not.toHaveAttribute('$dot');
    expect(badge).not.toHaveAttribute('$pulse');
    expect(badge).not.toHaveAttribute('onRemove');
  });
});

describe('AgentTagBadge', () => {
  it.each(Object.entries(theme.colors.agentTag))('paints the %s tag with its palette text color', (key, pair) => {
    const css = cssOf(<AgentTagBadge $color={key as AgentTagColor}>Revisão</AgentTagBadge>);

    expect(css).toContain(`color:${pair.text}`);
    expect(css).toContain(`background:${pair.background}`);
  });

  it('draws the colored dot and uses the body font, never the monospaced one', () => {
    const css = cssOf(<AgentTagBadge $color="teal">Revisão</AgentTagBadge>);

    expect(css).toContain('content:');
    expect(css).toContain('font-family:');
    expect(css).toContain('Inter');
    expect(css).not.toContain('JetBrains Mono');
  });

  it('omits the dot when $dot is false', () => {
    const css = cssOf(<AgentTagBadge $color="teal" $dot={false}>Revisão</AgentTagBadge>);

    expect(css).not.toContain('border-radius:50%');
  });

  it('falls back to slate for an unknown color', () => {
    const css = cssOf(<AgentTagBadge $color="unknown">Revisão</AgentTagBadge>);

    expect(css).toContain(`color:${theme.colors.agentTag.slate.text}`);
  });

  it('removes the tag from an accessible button without bubbling the click', async () => {
    const user = setupUser();
    const onRemove = vi.fn();
    const onParent = vi.fn();
    render(
      themed(
        <div onClick={onParent} role="presentation">
          <AgentTagBadge $color="pink" onRemove={onRemove} removeLabel="Remover tag Revisão">
            Revisão
          </AgentTagBadge>
        </div>,
      ),
    );

    await user.click(screen.getByRole('button', { name: 'Remover tag Revisão' }));

    expect(onRemove).toHaveBeenCalledTimes(1);
    expect(onParent).not.toHaveBeenCalled();
  });

  it('has no remove button without onRemove', () => {
    render(themed(<AgentTagBadge $color="lime">Revisão</AgentTagBadge>));

    expect(screen.queryByRole('button')).not.toBeInTheDocument();
  });
});
