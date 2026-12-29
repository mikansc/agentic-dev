import type { ReactElement } from 'react';
import { renderToString } from 'react-dom/server';
import { ServerStyleSheet, ThemeProvider } from 'styled-components';
import { render, screen } from '@testing-library/react';
import { Link } from 'react-router';
import { RouterHarness } from '../../test/router';
import { theme } from '../../styles/theme';
import {
  DividedSection,
  InsetCard,
  PAGE_MAX_WIDTH,
  PageContainer,
  PageHeader,
  PageTitle,
  Panel,
  Row,
  SectionHeader,
  Stack,
} from './layout';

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

describe('layout primitives', () => {
  it('emits CSS inside style[data-styled] tags', () => {
    expect(cssOf(<Stack>conteúdo</Stack>)).toContain('data-styled');
  });

  it('Stack is a vertical flex column with a 12px default gap', () => {
    const css = cssOf(<Stack>conteúdo</Stack>);
    expect(css).toContain('display:flex');
    expect(css).toContain('flex-direction:column');
    expect(css).toContain('gap:12px');
    expect(css).toContain('align-items:stretch');
  });

  it('Stack applies $gap, $align and $maxWidth as styles, not DOM attributes', () => {
    const css = cssOf(
      <Stack $gap={4} $align="flex-start" $maxWidth={640}>
        conteúdo
      </Stack>,
    );
    expect(css).toContain('gap:16px');
    expect(css).toContain('align-items:flex-start');
    expect(css).toContain('max-width:640px');

    expect(cssOf(<Stack $maxWidth="900px">conteúdo</Stack>)).toContain('max-width:900px');

    const { container } = renderWithTheme(
      <Stack $gap={4} $align="center" $maxWidth={640}>
        conteúdo
      </Stack>,
    );
    const stack = container.firstElementChild as HTMLElement;
    expect(stack.tagName).toBe('DIV');
    expect(stack).not.toHaveAttribute('$gap');
    expect(stack).not.toHaveAttribute('$align');
    expect(stack).not.toHaveAttribute('$maxWidth');
  });

  it('Row is a wrapping flex row with an 8px default gap', () => {
    const css = cssOf(<Row>conteúdo</Row>);
    expect(css).toContain('display:flex');
    expect(css).toContain('align-items:center');
    expect(css).toContain('gap:8px');
    expect(css).toContain('justify-content:flex-start');
    expect(css).toContain('flex-wrap:wrap');
  });

  it('Row forwards $gap, $justify, $align and $wrap as styles, not DOM attributes', () => {
    const css = cssOf(
      <Row $gap={3} $justify="space-between" $align="flex-start" $wrap={false}>
        conteúdo
      </Row>,
    );
    expect(css).toContain('gap:12px');
    expect(css).toContain('justify-content:space-between');
    expect(css).toContain('align-items:flex-start');
    expect(css).toContain('flex-wrap:nowrap');

    const { container } = renderWithTheme(
      <Row $gap={3} $align="flex-start">
        conteúdo
      </Row>,
    );
    const row = container.firstElementChild as HTMLElement;
    expect(row.tagName).toBe('DIV');
    expect(row).not.toHaveAttribute('$gap');
    expect(row).not.toHaveAttribute('$align');
  });

  it('Row supports $inline as inline-flex without leaking a DOM attribute', () => {
    const css = cssOf(<Row $inline>conteúdo</Row>);
    expect(css).toContain('display:inline-flex');

    const { container } = renderWithTheme(<Row $inline>conteúdo</Row>);
    const row = container.firstElementChild as HTMLElement;
    expect(row).not.toHaveAttribute('$inline');
  });

  it('Stack supports $flex and $minHeight without leaking DOM attributes', () => {
    const css = cssOf(
      <Stack $flex={1} $minHeight={200}>
        conteúdo
      </Stack>,
    );
    expect(css).toContain('flex:1');
    expect(css).toContain('min-height:200px');

    const { container } = renderWithTheme(
      <Stack $flex={1} $minHeight={200}>
        conteúdo
      </Stack>,
    );
    const stack = container.firstElementChild as HTMLElement;
    expect(stack).not.toHaveAttribute('$flex');
    expect(stack).not.toHaveAttribute('$minHeight');
  });

  it('Row supports $flex and $fullWidth without leaking DOM attributes', () => {
    const css = cssOf(
      <Row $flex={1} $fullWidth>
        conteúdo
      </Row>,
    );
    expect(css).toContain('flex:1');
    expect(css).toContain('width:100%');

    const { container } = renderWithTheme(
      <Row $flex={1} $fullWidth>
        conteúdo
      </Row>,
    );
    const row = container.firstElementChild as HTMLElement;
    expect(row).not.toHaveAttribute('$flex');
    expect(row).not.toHaveAttribute('$fullWidth');
  });

  it('PageContainer is a 1280px-wide centered flex column that fills the available height', () => {
    const css = cssOf(<PageContainer>conteúdo</PageContainer>);
    expect(css).toContain('display:flex');
    expect(css).toContain('flex:1');
    expect(css).not.toContain('min-height:0');
    expect(css).toContain('flex-direction:column');
    expect(css).toContain('gap:16px');
    expect(css).toContain('width:100%');
    expect(css).toContain(`max-width:${PAGE_MAX_WIDTH}px`);
    expect(css).toContain('margin:0 auto');

    const { container } = renderWithTheme(<PageContainer>conteúdo</PageContainer>);
    const page = container.firstElementChild as HTMLElement;
    expect(page.tagName).toBe('DIV');
    expect(page).toHaveTextContent('conteúdo');
  });

  it('Panel keeps the surface defaults and renders a section', () => {
    const css = cssOf(<Panel>painel</Panel>);
    expect(css).toContain('background:#151a21');
    expect(css).toContain('border:1px solid #272f3a');
    expect(css).toContain('border-radius:10px');
    expect(css).toContain('padding:16px');
    expect(css).not.toContain('display:flex');

    const { container } = renderWithTheme(<Panel>painel</Panel>);
    expect(container.firstElementChild?.tagName).toBe('SECTION');
  });

  it('Panel $gap turns it into a flex column with the requested spacing', () => {
    const css = cssOf(<Panel $gap={3}>painel</Panel>);
    expect(css).toContain('display:flex');
    expect(css).toContain('flex-direction:column');
    expect(css).toContain('gap:12px');

    const { container } = renderWithTheme(<Panel $gap={3}>painel</Panel>);
    expect(container.firstElementChild).not.toHaveAttribute('$gap');
  });

  it('PageHeader renders an h1 capped at 20px/700 with optional slots', () => {
    const css = cssOf(
      <PageHeader
        title="Projetos"
        description="Todos os projetos"
        actions={<button type="button">Novo</button>}
        backLink={<a href="/voltar">Voltar</a>}
      />,
    );
    expect(css).toContain('font-size:20px');
    expect(css).toContain('font-weight:700');
    expect(css).toContain('line-height:1.3');

    renderWithTheme(
      <PageHeader
        title="Projetos"
        description="Todos os projetos"
        actions={<button type="button">Novo</button>}
        backLink={<a href="/voltar">Voltar</a>}
      />,
    );
    expect(screen.getByRole('heading', { level: 1, name: 'Projetos' })).toBeInTheDocument();
    expect(screen.getByText('Todos os projetos')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Novo' })).toBeInTheDocument();
    expect(screen.getByRole('link', { name: 'Voltar' })).toHaveAttribute('href', '/voltar');
  });

  it('PageHeader omits optional slots when they are not provided', () => {
    const { container } = renderWithTheme(<PageHeader title="Projetos" />);
    const header = container.firstElementChild as HTMLElement;
    expect(header.tagName).toBe('HEADER');
    expect(screen.queryByRole('button')).not.toBeInTheDocument();
    expect(screen.queryByRole('link')).not.toBeInTheDocument();
    expect(header.querySelector('p')).toBeNull();
  });

  it('PageHeader with an editor keeps the current title in a visually hidden h1 and shows the editor instead', () => {
    renderWithTheme(<PageHeader title="Título atual" editor={<input aria-label="Campo" />} />);
    const heading = screen.getByRole('heading', { level: 1, name: 'Título atual' });
    expect(heading).toHaveStyle({ width: '1px', height: '1px', overflow: 'hidden', position: 'absolute' });
    expect(screen.getByRole('textbox', { name: 'Campo' })).toBeInTheDocument();
  });

  it('PageHeader without an editor shows the title in the visible h1', () => {
    renderWithTheme(<PageHeader title="Título atual" />);
    expect(screen.getByRole('heading', { level: 1, name: 'Título atual' })).not.toHaveStyle({ width: '1px' });
  });

  it('SectionHeader defaults to a 16px h2 and honors level 3 as a 15px h3', () => {
    const h2Css = cssOf(<SectionHeader title="Configurações" />);
    expect(h2Css).toContain('font-size:16px');
    expect(h2Css).toContain('font-weight:600');
    expect(h2Css).not.toContain('border-bottom');

    const { container: h2Container } = renderWithTheme(<SectionHeader title="Configurações" />);
    expect(h2Container.firstElementChild?.tagName).toBe('HEADER');
    expect(screen.getByRole('heading', { level: 2, name: 'Configurações' })).toBeInTheDocument();

    const h3Css = cssOf(<SectionHeader title="Detalhes" level={3} />);
    expect(h3Css).toContain('font-size:15px');

    renderWithTheme(<SectionHeader title="Detalhes" level={3} />);
    expect(screen.getByRole('heading', { level: 3, name: 'Detalhes' })).toBeInTheDocument();
  });

  it('SectionHeader supports description, actions and $bordered', () => {
    const css = cssOf(
      <SectionHeader
        title="Configurações"
        description="Ajustes do projeto"
        actions={<button type="button">Editar</button>}
        $bordered
      />,
    );
    expect(css).toContain('border-bottom:1px solid #272f3a');
    expect(css).toContain('padding-bottom:8px');

    const { container } = renderWithTheme(
      <SectionHeader
        title="Configurações"
        description="Ajustes do projeto"
        actions={<button type="button">Editar</button>}
        $bordered
      />,
    );
    expect(screen.getByText('Ajustes do projeto')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Editar' })).toBeInTheDocument();
    expect(container.firstElementChild).not.toHaveAttribute('$bordered');
  });

  it('Stack and Row accept numeric $minWidth in pixels and CSS strings', () => {
    const stackCss = cssOf(<Stack $minWidth={320}>conteúdo</Stack>);
    expect(stackCss).toContain('min-width:320px');
    expect(cssOf(<Stack $minWidth="50%">conteúdo</Stack>)).toContain('min-width:50%');

    const rowCss = cssOf(<Row $minWidth={240}>conteúdo</Row>);
    expect(rowCss).toContain('min-width:240px');
    expect(cssOf(<Row $minWidth="12rem">conteúdo</Row>)).toContain('min-width:12rem');

    const { container } = renderWithTheme(
      <Stack $minWidth={320}>
        <Row $minWidth={240}>conteúdo</Row>
      </Stack>,
    );
    const stack = container.firstElementChild as HTMLElement;
    const row = stack.firstElementChild as HTMLElement;
    expect(stack).not.toHaveAttribute('$minWidth');
    expect(row).not.toHaveAttribute('$minWidth');
  });

  it('Panel $align implies a flex column and $width normalizes pixels', () => {
    const css = cssOf(
      <Panel $align="center" $width={480}>
        painel
      </Panel>,
    );
    expect(css).toContain('display:flex');
    expect(css).toContain('flex-direction:column');
    expect(css).toContain('align-items:center');
    expect(css).toContain('width:480px');

    expect(cssOf(<Panel $width="100%">painel</Panel>)).toContain('width:100%');

    const { container } = renderWithTheme(
      <Panel $align="center" $width={480}>
        painel
      </Panel>,
    );
    expect(container.firstElementChild).not.toHaveAttribute('$align');
    expect(container.firstElementChild).not.toHaveAttribute('$width');
  });

  it('Panel $gap and $align share the same flex column', () => {
    const css = cssOf(
      <Panel $gap={3} $align="flex-start">
        painel
      </Panel>,
    );
    expect(css).toContain('gap:12px');
    expect(css).toContain('align-items:flex-start');
  });

  it('Panel $padding and $radius use theme tokens without leaking props', () => {
    const padded = cssOf(
      <Panel $padding={2} $radius="sm">
        painel
      </Panel>,
    );
    expect(padded).toContain('padding:8px');
    expect(padded).toContain('border-radius:6px');

    const dense = cssOf(<Panel $padding={0}>painel</Panel>);
    expect(dense).toContain('padding:0px');

    const { container } = renderWithTheme(
      <Panel $padding={2} $radius="sm">
        painel
      </Panel>,
    );
    const panel = container.firstElementChild as HTMLElement;
    expect(panel.tagName).toBe('SECTION');
    expect(panel).not.toHaveAttribute('$padding');
    expect(panel).not.toHaveAttribute('$radius');
  });

  it('Panel keeps the default padding and radius when the new props are omitted', () => {
    const css = cssOf(<Panel>painel</Panel>);
    expect(css).toContain('padding:16px');
    expect(css).toContain('border-radius:10px');
  });

  it('PageHeader supports $bordered and $align without leaking the props', () => {
    const css = cssOf(<PageHeader title="Projetos" $bordered $align="flex-end" />);
    expect(css).toContain('border-bottom:1px solid #272f3a');
    expect(css).toContain('padding-bottom:16px');
    expect(css).toContain('align-items:flex-end');

    const { container } = renderWithTheme(
      <PageHeader title="Projetos" $bordered $align="flex-end" />,
    );
    const header = container.firstElementChild as HTMLElement;
    expect(header.tagName).toBe('HEADER');
    expect(header).not.toHaveAttribute('$bordered');
    expect(header).not.toHaveAttribute('$align');
  });

  it('PageTitle is exported as a 20px/700 h1', () => {
    const css = cssOf(<PageTitle>Projetos</PageTitle>);
    expect(css).toContain('font-size:20px');
    expect(css).toContain('font-weight:700');
    expect(css).toContain('line-height:1.3');

    renderWithTheme(<PageTitle>Projetos</PageTitle>);
    expect(screen.getByRole('heading', { level: 1, name: 'Projetos' })).toBeInTheDocument();
  });

  it('InsetCard renders the raised bordered inset surface', () => {
    const css = cssOf(<InsetCard>cartão</InsetCard>);
    expect(css).toContain('background:#1c222b');
    expect(css).toContain('border:1px solid #272f3a');
    expect(css).toContain('border-radius:10px');
    expect(css).toContain('padding:12px');
    expect(css).toContain('display:flex');
    expect(css).toContain('flex-direction:column');
    expect(css).toContain('gap:4px');
    expect(css).not.toContain('border-color');

    const { container } = renderWithTheme(<InsetCard>cartão</InsetCard>);
    expect(container.firstElementChild?.tagName).toBe('DIV');
  });

  it('InsetCard inherits the surrounding ink and removes the link underline', () => {
    const css = cssOf(<InsetCard>cartão</InsetCard>);
    expect(css).toContain('color:inherit');
    expect(css).toContain('text-align:inherit');
    expect(css).toContain('text-decoration:none');
  });

  it('InsetCard $row, $gap, $padding, $radius and $surface use theme tokens', () => {
    const css = cssOf(
      <InsetCard $row $gap={2} $padding={1} $radius="sm" $surface="surface">
        linha
      </InsetCard>,
    );
    expect(css).toContain('flex-direction:row');
    expect(css).toContain('gap:8px');
    expect(css).toContain('padding:4px');
    expect(css).toContain('border-radius:6px');
    expect(css).toContain('background:#151a21');

    const column = cssOf(<InsetCard $row={false}>cartão</InsetCard>);
    expect(column).toContain('flex-direction:column');
    expect(column).toContain('background:#1c222b');

    const { container } = renderWithTheme(
      <InsetCard $row $gap={2} $padding={1} $radius="sm" $surface="surface">
        linha
      </InsetCard>,
    );
    const card = container.firstElementChild as HTMLElement;
    expect(card).not.toHaveAttribute('$row');
    expect(card).not.toHaveAttribute('$gap');
    expect(card).not.toHaveAttribute('$padding');
    expect(card).not.toHaveAttribute('$radius');
    expect(card).not.toHaveAttribute('$surface');
  });

  it('InsetCard $interactive adds hover and :focus-visible outlines', () => {
    const css = cssOf(<InsetCard $interactive>cartão</InsetCard>);
    expect(css).toContain('cursor:pointer');
    expect(css).toContain('border-color:#6c8cff');
    expect(css).toContain('outline:2px solid #6c8cff');
    expect(css).toContain('outline-offset:-2px');
  });

  it('InsetCard $lifted adds the theme shadow and the primary border; it is off by default', () => {
    const lifted = cssOf(<InsetCard $lifted>cartão</InsetCard>);
    expect(lifted).toContain('box-shadow:0 8px 24px rgba(0, 0, 0, 0.35)');
    expect(lifted).toContain('border-color:#6c8cff');

    const plain = cssOf(<InsetCard>cartão</InsetCard>);
    expect(plain).not.toContain('box-shadow');
    expect(plain).not.toContain('border-color');

    const { container } = renderWithTheme(<InsetCard $lifted>cartão</InsetCard>);
    expect(container.firstElementChild).not.toHaveAttribute('$lifted');
  });

  it('InsetCard $align, $width and $minHeight normalize layout values', () => {
    const css = cssOf(
      <InsetCard $align="center" $width={420} $minHeight={200}>
        cartão
      </InsetCard>,
    );
    expect(css).toContain('align-items:center');
    expect(css).toContain('width:420px');
    expect(css).toContain('min-height:200px');

    expect(cssOf(<InsetCard $width="50%" $minHeight="10rem">cartão</InsetCard>)).toContain('width:50%');
    expect(cssOf(<InsetCard $width="50%" $minHeight="10rem">cartão</InsetCard>)).toContain(
      'min-height:10rem',
    );

    const { container } = renderWithTheme(
      <InsetCard $align="center" $width={420} $minHeight={200}>
        cartão
      </InsetCard>,
    );
    const card = container.firstElementChild as HTMLElement;
    expect(card).not.toHaveAttribute('$align');
    expect(card).not.toHaveAttribute('$width');
    expect(card).not.toHaveAttribute('$minHeight');
  });

  it('InsetCard is polymorphic and renders as a Link', () => {
    render(
      <RouterHarness>
        <ThemeProvider theme={theme}>
          <InsetCard as={Link} to="/projetos" $interactive>
            Projetos
          </InsetCard>
        </ThemeProvider>
      </RouterHarness>,
    );

    const link = screen.getByRole('link', { name: 'Projetos' });
    expect(link.tagName).toBe('A');
    expect(link).toHaveAttribute('href', '/projetos');
  });

  it('DividedSection renders a divided flex column with the theme defaults', () => {
    const css = cssOf(<DividedSection>conteúdo</DividedSection>);
    expect(css).toContain('display:flex');
    expect(css).toContain('flex-direction:column');
    expect(css).toContain('gap:12px');
    expect(css).toContain('border-top:1px solid #272f3a');
    expect(css).toContain('padding-top:12px');

    const { container } = renderWithTheme(<DividedSection>conteúdo</DividedSection>);
    const section = container.firstElementChild as HTMLElement;
    expect(section.tagName).toBe('SECTION');
    expect(section).toHaveTextContent('conteúdo');
    expect(section).not.toHaveAttribute('$gap');
    expect(section).not.toHaveAttribute('$maxWidth');
  });

  it('DividedSection applies $gap and $maxWidth from the theme', () => {
    const css = cssOf(
      <DividedSection $gap={2} $maxWidth={640}>
        conteúdo
      </DividedSection>,
    );
    expect(css).toContain('gap:8px');
    expect(css).toContain('max-width:640px');

    expect(cssOf(<DividedSection $maxWidth="100%">conteúdo</DividedSection>)).toContain('max-width:100%');

    const { container } = renderWithTheme(
      <DividedSection $gap={2} $maxWidth={640}>
        conteúdo
      </DividedSection>,
    );
    const section = container.firstElementChild as HTMLElement;
    expect(section).not.toHaveAttribute('$gap');
    expect(section).not.toHaveAttribute('$maxWidth');
  });
});
