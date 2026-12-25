import { fireEvent, render, screen } from '@testing-library/react';
import type { ReactElement } from 'react';
import { renderToString } from 'react-dom/server';
import { ServerStyleSheet, ThemeProvider } from 'styled-components';
import { theme } from '../../styles/theme';
import {
  Avatar,
  CodeBlock,
  DescriptionList,
  Disclosure,
  EmptyState,
  LoadingState,
  ProgressBar,
  type DescriptionListLayout,
} from './data-display';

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

describe('EmptyState', () => {
  it('renders the title, description and action with a decorative icon', () => {
    render(
      themed(
        <EmptyState
          title="Nenhum item"
          description="Crie o primeiro item para começar."
          icon={<svg data-testid="empty-icon" />}
          action={<button type="button">Criar item</button>}
        />,
      ),
    );

    expect(screen.getByText('Nenhum item')).toBeInTheDocument();
    expect(screen.getByText('Crie o primeiro item para começar.')).toBeInTheDocument();
    expect(screen.getByTestId('empty-icon').closest('[aria-hidden="true"]')).not.toBeNull();
    expect(screen.getByRole('button', { name: 'Criar item' })).toBeInTheDocument();
  });

  it('uses the dashed surface treatment from the theme', () => {
    const css = cssOf(<EmptyState title="Vazio" />);

    expect(css).toContain('border:1px dashed #272f3a');
    expect(css).toContain('border-radius:10px');
    expect(css).toContain('background:#151a21');
    expect(css).toContain('padding:24px 16px');
    expect(css).toContain('text-align:center');
  });
});

describe('LoadingState', () => {
  it('announces the pt-BR default message as a status', () => {
    render(themed(<LoadingState />));

    const status = screen.getByRole('status');
    expect(status).toHaveTextContent('Carregando…');
  });

  it('accepts a custom label or children', () => {
    const { rerender } = render(themed(<LoadingState label="Buscando chamadas…" />));
    expect(screen.getByRole('status')).toHaveTextContent('Buscando chamadas…');

    rerender(themed(<LoadingState label="ignorado">Carregando detalhes…</LoadingState>));
    expect(screen.getByRole('status')).toHaveTextContent('Carregando detalhes…');
  });
});

describe('DescriptionList', () => {
  const items = (
    <>
      <dt>Projeto</dt>
      <dd>Alpha</dd>
      <dt>Runs</dt>
      <dd>42</dd>
    </>
  );

  it('renders a semantic description list', () => {
    render(themed(<DescriptionList>{items}</DescriptionList>));

    const term = screen.getByText('Projeto');
    const definition = screen.getByText('Alpha');
    expect(term.tagName).toBe('DT');
    expect(definition.tagName).toBe('DD');
    expect(term.closest('dl')).not.toBeNull();
  });

  it.each<{ layout: DescriptionListLayout; expected: string; absent?: string }>([
    { layout: 'rows', expected: 'grid-template-columns:max-content 1fr', absent: 'repeat(auto-fill' },
    { layout: 'grid', expected: 'grid-template-columns:repeat(auto-fill, minmax(180px, 1fr))', absent: 'max-content' },
    { layout: 'inline', expected: 'display:flex', absent: 'grid-template-columns' },
  ])('applies the $layout=$layout arrangement', ({ layout, expected, absent }) => {
    const css = cssOf(<DescriptionList $layout={layout}>{items}</DescriptionList>);

    expect(css).toContain(expected);
    if (absent) expect(css).not.toContain(absent);
  });

  it('defaults to the rows layout and tones the terms', () => {
    const css = cssOf(<DescriptionList>{items}</DescriptionList>);

    expect(css).toContain('grid-template-columns:max-content 1fr');
    expect(css).toContain('color:#8b95a5');
    expect(css).toContain('font-size:12px');
    expect(css).toContain('margin:0');
  });

  it('does not leak $layout to the DOM', () => {
    render(
      themed(
        <DescriptionList data-testid="list" $layout="grid">
          {items}
        </DescriptionList>,
      ),
    );

    expect(screen.getByTestId('list')).not.toHaveAttribute('$layout');
  });
});

describe('CodeBlock', () => {
  it('renders literal code on the terminal surface with JetBrains Mono 12px', () => {
    render(themed(<CodeBlock>{'line 1\n  line 2'}</CodeBlock>));

    expect(screen.getByText(/line 1/)).toBeInTheDocument();

    const css = cssOf(<CodeBlock>const value = 1;</CodeBlock>);
    expect(css).toContain('background:#0a0c10');
    expect(css).toContain('border:1px solid #272f3a');
    expect(css).toContain("font-family:'JetBrains Mono','SF Mono',Menlo,monospace");
    expect(css).toContain('font-size:12px');
    expect(css).toContain('white-space:pre');
    expect(css).toContain('overflow-x:auto');
  });

  it('$maxHeight accepts pixels and CSS strings and scrolls beyond the limit', () => {
    const numeric = cssOf(<CodeBlock $maxHeight={240}>const value = 1;</CodeBlock>);
    expect(numeric).toContain('max-height:240px');
    expect(numeric).toContain('overflow:auto');

    expect(cssOf(<CodeBlock $maxHeight="50vh">const value = 1;</CodeBlock>)).toContain('max-height:50vh');

    const unlimited = cssOf(<CodeBlock $maxHeight="none">const value = 1;</CodeBlock>);
    expect(unlimited).not.toContain('max-height');
    expect(unlimited).not.toContain('overflow:auto');
  });

  it('$wrap replaces the literal line with pre-wrap and word breaking', () => {
    const css = cssOf(<CodeBlock $wrap>{'linha muito longa'}</CodeBlock>);
    expect(css).toContain('white-space:pre-wrap');
    expect(css).toContain('word-break:break-word');

    const plain = cssOf(<CodeBlock>linha muito longa</CodeBlock>);
    expect(plain).not.toContain('white-space:pre-wrap');
    expect(plain).not.toContain('word-break');
  });

  it('does not leak $maxHeight or $wrap to the DOM', () => {
    render(themed(<CodeBlock data-testid="code" $maxHeight={240} $wrap>codigo</CodeBlock>));

    const code = screen.getByTestId('code');
    expect(code).not.toHaveAttribute('$maxHeight');
    expect(code).not.toHaveAttribute('$wrap');
  });
});

describe('Disclosure', () => {
  it('renders native details/summary elements around the content', () => {
    render(themed(<Disclosure summary="Avançado">conteúdo revelado</Disclosure>));

    const summary = screen.getByText('Avançado');
    expect(summary.tagName).toBe('SUMMARY');
    expect(summary.closest('details')).not.toBeNull();
    expect(screen.getByText('conteúdo revelado')).toBeInTheDocument();
  });

  it('starts closed and honors the native open attribute', () => {
    const { container, rerender } = render(themed(<Disclosure summary="Ver">conteúdo</Disclosure>));
    expect(container.querySelector('details')).not.toHaveAttribute('open');

    rerender(themed(<Disclosure summary="Ver" open>conteúdo</Disclosure>));
    expect(container.querySelector('details')).toHaveAttribute('open');
  });

  it('keeps the native onToggle handler wired', () => {
    const onToggle = vi.fn();
    const { container } = render(
      themed(<Disclosure summary="Ver" onToggle={onToggle}>conteúdo</Disclosure>),
    );

    fireEvent(container.querySelector('details') as HTMLDetailsElement, new Event('toggle', { bubbles: true }));

    expect(onToggle).toHaveBeenCalledTimes(1);
  });

  it('styles the summary with a pointer cursor, muted tone and sm/md sizes', () => {
    const small = cssOf(<Disclosure summary="Ver">conteúdo</Disclosure>);
    expect(small).toContain('cursor:pointer');
    expect(small).toContain('color:#8b95a5');
    expect(small).toContain('font-size:12px');

    expect(cssOf(<Disclosure summary="Ver" $size="md">conteúdo</Disclosure>)).toContain('font-size:13px');
  });

  it('does not leak $size to the DOM', () => {
    const { container } = render(themed(<Disclosure summary="Ver" $size="md">conteúdo</Disclosure>));

    expect(container.querySelector('details')).not.toHaveAttribute('$size');
    expect(container.querySelector('summary')).not.toHaveAttribute('$size');
  });
});

describe('Disclosure panel variant', () => {
  it('stays a plain summary by default, with no border', () => {
    expect(cssOf(<Disclosure summary="Ver">conteúdo</Disclosure>)).not.toContain('border:1px solid');
  });

  it('draws a bordered accordion panel with a highlighted summary', () => {
    const css = cssOf(<Disclosure summary="Ver" $variant="panel">conteúdo</Disclosure>);

    expect(css).toContain('border:1px solid');
    expect(css).toContain('font-weight:600');
  });

  it('starts closed, opens natively and does not leak $variant to the DOM', () => {
    const { container } = render(themed(<Disclosure summary="Ver" $variant="panel">conteúdo</Disclosure>));

    expect(container.querySelector('details')).not.toHaveAttribute('open');
    expect(container.querySelector('details')).not.toHaveAttribute('$variant');
    expect(container.querySelector('summary')).not.toHaveAttribute('$variant');
  });
});

describe('Avatar', () => {
  it('renders the image with its accessible alt and the full-radius circle', () => {
    render(themed(<Avatar src="https://example.com/ana.png" alt="Ana" />));

    const image = screen.getByRole('img', { name: 'Ana' });
    expect(image).toHaveAttribute('src', 'https://example.com/ana.png');

    const css = cssOf(<Avatar src="https://example.com/ana.png" alt="Ana" />);
    expect(css).toContain('border-radius:50%');
    expect(css).toContain('object-fit:cover');
  });

  it('falls back to the UserRound icon without a source', () => {
    const { container } = render(themed(<Avatar alt="Ana" />));

    expect(container.querySelector('img')).toBeNull();
    expect(container.querySelector('svg')).not.toBeNull();
    expect(screen.getByRole('img', { name: 'Ana' })).toBeInTheDocument();
  });

  it('keeps the fallback decorative when no alt is given', () => {
    const { container } = render(themed(<Avatar />));

    expect(screen.queryByRole('img')).not.toBeInTheDocument();
    expect(container.querySelector('svg')).toHaveAttribute('aria-hidden', 'true');
  });

  it.each([
    { size: 'sm' as const, diameter: '24px' },
    { size: 'md' as const, diameter: '32px' },
    { size: 'lg' as const, diameter: '40px' },
  ])('uses the $size=$size diameter of $diameter', ({ size, diameter }) => {
    const css = cssOf(<Avatar $size={size} />);

    expect(css).toContain(`width:${diameter}`);
    expect(css).toContain(`height:${diameter}`);
  });

  it('does not leak $size to the DOM', () => {
    render(themed(<Avatar data-testid="avatar" $size="lg" />));

    expect(screen.getByTestId('avatar')).not.toHaveAttribute('$size');
  });
});

describe('ProgressBar', () => {
  it('exposes role=progressbar with complete ARIA values', () => {
    render(themed(<ProgressBar value={42} max={100} label="Progresso do clone" />));

    const bar = screen.getByRole('progressbar', { name: 'Progresso do clone' });
    expect(bar).toHaveAttribute('aria-valuenow', '42');
    expect(bar).toHaveAttribute('aria-valuemin', '0');
    expect(bar).toHaveAttribute('aria-valuemax', '100');
  });

  it('defaults max to 100 and clamps the value to the interval', () => {
    const { rerender } = render(themed(<ProgressBar value={25} label="Progresso" />));
    expect(screen.getByRole('progressbar')).toHaveAttribute('aria-valuemax', '100');
    expect(cssOf(<ProgressBar value={25} />)).toContain('width:25%');

    rerender(themed(<ProgressBar value={180} max={100} label="Progresso" />));
    expect(screen.getByRole('progressbar')).toHaveAttribute('aria-valuenow', '100');
    expect(cssOf(<ProgressBar value={180} />)).toContain('width:100%');

    rerender(themed(<ProgressBar value={-20} max={100} label="Progresso" />));
    expect(screen.getByRole('progressbar')).toHaveAttribute('aria-valuenow', '0');
    expect(cssOf(<ProgressBar value={-20} />)).toContain('width:0%');
  });

  it('falls back to 100 when max is not positive', () => {
    render(themed(<ProgressBar value={10} max={0} label="Progresso" />));

    const bar = screen.getByRole('progressbar');
    expect(bar).toHaveAttribute('aria-valuemax', '100');
    expect(bar).toHaveAttribute('aria-valuenow', '10');
  });

  it('does not leak the value props to the DOM', () => {
    render(themed(<ProgressBar data-testid="bar" value={10} max={20} label="Progresso" />));

    const bar = screen.getByTestId('bar');
    expect(bar).not.toHaveAttribute('value');
    expect(bar).not.toHaveAttribute('max');
  });
});
