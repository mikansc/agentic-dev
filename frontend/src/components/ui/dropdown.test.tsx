import { useRef, useState, type ReactElement } from 'react';
import { renderToString } from 'react-dom/server';
import { Link } from 'react-router';
import { RouterHarness } from '../../test/router';
import { ServerStyleSheet, ThemeProvider } from 'styled-components';
import { render, screen } from '@testing-library/react';
import { theme } from '../../styles/theme';
import { GlobalStyles } from '../../styles/GlobalStyles';
import { DropdownItem, DropdownMenu, DropdownSeparator, Popover } from './dropdown';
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

function MenuHarness({ onAncestorKeyDown }: { onAncestorKeyDown?: () => void }) {
  const [open, setOpen] = useState(false);
  const trigger = useRef<HTMLButtonElement>(null);
  return (
    <ThemeProvider theme={theme}>
      <div onKeyDown={onAncestorKeyDown}>
        <div style={{ position: 'relative' }}>
          <button ref={trigger} type="button" onClick={() => setOpen((value) => !value)}>
            Ações
          </button>
          <DropdownMenu open={open} onDismiss={() => setOpen(false)} triggerRef={trigger} label="Ações do card">
            <DropdownItem>Editar</DropdownItem>
            <DropdownItem disabled>Excluir</DropdownItem>
            <DropdownSeparator />
            <DropdownItem>Arquivar</DropdownItem>
          </DropdownMenu>
        </div>
        <button type="button">Fora</button>
      </div>
    </ThemeProvider>
  );
}

async function openMenu(user: ReturnType<typeof setupUser>) {
  await user.click(screen.getByRole('button', { name: 'Ações' }));
  return screen.getByRole('menu', { name: 'Ações do card' });
}

describe('Popover', () => {
  it('anchors below the trigger with the dropdown layer, theme shadow and scrollable max-height', () => {
    const css = cssOf(<Popover>conteúdo</Popover>);
    expect(css).toContain('position:absolute');
    expect(css).toContain('top:calc(100% + 6px)');
    expect(css).toContain('left:0');
    expect(css).toContain('z-index:40');
    expect(css).toContain('max-height:280px');
    expect(css).toContain('overflow-y:auto');
    expect(css).toContain('box-shadow:0 8px 24px rgba(0, 0, 0, 0.35)');
  });

  it('supports right alignment and a custom max-height', () => {
    const css = cssOf(<Popover $align="right" $maxHeight="160px">conteúdo</Popover>);
    expect(css).toContain('right:0');
    expect(css).toContain('max-height:160px');
    expect(css).not.toContain('left:0');
  });

  it('$width accepts pixels and CSS strings, always bounded by the viewport', () => {
    const numeric = cssOf(<Popover $width={280}>conteúdo</Popover>);
    expect(numeric).toContain('width:280px');
    expect(numeric).toContain('max-width:calc(100vw - 32px)');

    const custom = cssOf(<Popover $width="24rem">conteúdo</Popover>);
    expect(custom).toContain('width:24rem');
    expect(custom).toContain('max-width:calc(100vw - 32px)');

    const auto = cssOf(<Popover>conteúdo</Popover>);
    expect(auto).not.toContain('max-width:calc(100vw - 32px)');
  });
});

describe('DropdownMenu', () => {
  it('passes width through to the popover without leaking it to the DOM', () => {
    const css = cssOf(
      <DropdownMenu open onDismiss={() => {}} label="Largo" width={280}>
        <DropdownItem>Editar</DropdownItem>
      </DropdownMenu>,
    );
    expect(css).toContain('width:280px');
    expect(css).toContain('max-width:calc(100vw - 32px)');

    render(
      <ThemeProvider theme={theme}>
        <DropdownMenu open onDismiss={() => {}} label="Largo" width={280}>
          <DropdownItem>Editar</DropdownItem>
        </DropdownMenu>
      </ThemeProvider>,
    );
    expect(screen.getByRole('menu', { name: 'Largo' })).not.toHaveAttribute('width');
  });

  it('renders a labelled menu and focuses the first enabled item on open', async () => {
    const user = setupUser();
    render(<MenuHarness />);

    const menu = await openMenu(user);

    expect(menu).toHaveAttribute('role', 'menu');
    expect(screen.getByRole('menuitem', { name: 'Editar' })).toHaveFocus();
    expect(screen.getByRole('menuitem', { name: 'Excluir' })).toBeDisabled();
    expect(screen.getByRole('separator')).toBeInTheDocument();
  });

  it('cycles through enabled items with ArrowDown and ArrowUp', async () => {
    const user = setupUser();
    render(<MenuHarness />);
    await openMenu(user);

    const editar = screen.getByRole('menuitem', { name: 'Editar' });
    const arquivar = screen.getByRole('menuitem', { name: 'Arquivar' });

    expect(editar).toHaveFocus();
    await user.keyboard('{ArrowDown}');
    expect(arquivar).toHaveFocus();
    await user.keyboard('{ArrowDown}');
    expect(editar).toHaveFocus();
    await user.keyboard('{ArrowUp}');
    expect(arquivar).toHaveFocus();
    await user.keyboard('{ArrowUp}');
    expect(editar).toHaveFocus();
  });

  it('keeps an aria-disabled item in the arrow navigation, unlike a disabled one', async () => {
    const user = setupUser();
    render(
      <ThemeProvider theme={theme}>
        <DropdownMenu open onDismiss={() => undefined} label="Ações do arquivo">
          <DropdownItem>Visualizar</DropdownItem>
          <DropdownItem disabled>Renomear</DropdownItem>
          <DropdownItem aria-disabled="true" aria-describedby="motivo">
            Excluir
          </DropdownItem>
        </DropdownMenu>
        <p id="motivo">O refinamento já começou</p>
      </ThemeProvider>,
    );

    expect(screen.getByRole('menuitem', { name: 'Visualizar' })).toHaveFocus();
    await user.keyboard('{ArrowDown}');
    const excluir = screen.getByRole('menuitem', { name: 'Excluir' });
    expect(excluir).toHaveFocus();
    expect(excluir).toHaveAccessibleDescription('O refinamento já começou');
    await user.keyboard('{ArrowDown}');
    expect(screen.getByRole('menuitem', { name: 'Visualizar' })).toHaveFocus();
  });

  it('jumps to the first and last enabled items with Home and End', async () => {
    const user = setupUser();
    render(<MenuHarness />);
    await openMenu(user);

    const editar = screen.getByRole('menuitem', { name: 'Editar' });
    const arquivar = screen.getByRole('menuitem', { name: 'Arquivar' });

    await user.keyboard('{End}');
    expect(arquivar).toHaveFocus();
    await user.keyboard('{Home}');
    expect(editar).toHaveFocus();
  });

  it('closes on an outside click', async () => {
    const user = setupUser();
    render(<MenuHarness />);
    await openMenu(user);

    await user.click(screen.getByRole('button', { name: 'Fora' }));

    expect(screen.queryByRole('menu')).not.toBeInTheDocument();
  });

  it('closes on Escape without propagating to ancestors and restores focus to the trigger', async () => {
    const user = setupUser();
    const onAncestorKeyDown = vi.fn();
    render(<MenuHarness onAncestorKeyDown={onAncestorKeyDown} />);
    await openMenu(user);

    await user.keyboard('{Escape}');

    expect(screen.queryByRole('menu')).not.toBeInTheDocument();
    expect(onAncestorKeyDown).not.toHaveBeenCalled();
    expect(screen.getByRole('button', { name: 'Ações' })).toHaveFocus();
  });

  it('closes on Tab', async () => {
    const user = setupUser();
    render(<MenuHarness />);
    await openMenu(user);

    await user.keyboard('{Tab}');

    expect(screen.queryByRole('menu')).not.toBeInTheDocument();
  });

  it('renders items as links when polymorphic', async () => {
    const user = setupUser();
    render(
      <RouterHarness>
        <ThemeProvider theme={theme}>
          <div style={{ position: 'relative' }}>
            <button type="button">Menu</button>
            <DropdownMenu open onDismiss={() => {}} label="Links">
              <DropdownItem as={Link} to="/epicos" role="menuitem">
                Épicos
              </DropdownItem>
              <DropdownItem as="a" href="/fora" role="menuitem">
                Fora
              </DropdownItem>
            </DropdownMenu>
          </div>
        </ThemeProvider>
      </RouterHarness>,
    );

    const internal = screen.getByRole('menuitem', { name: 'Épicos' });
    const external = screen.getByRole('menuitem', { name: 'Fora' });
    expect(internal.tagName).toBe('A');
    expect(internal).toHaveAttribute('href', '/epicos');
    expect(external.tagName).toBe('A');
    expect(external).toHaveAttribute('href', '/fora');
    await user.keyboard('{ArrowDown}');
    expect(external).toHaveFocus();
  });
});

describe('DropdownItem', () => {
  it('uses the danger token for destructive actions', () => {
    const css = cssOf(<DropdownItem $danger>Excluir</DropdownItem>);
    expect(css).toContain('color:#ef5f5f');
  });

  it('dims an aria-disabled item like a disabled one and keeps its hover plain', () => {
    const css = cssOf(<DropdownItem aria-disabled="true">Excluir</DropdownItem>);
    expect(css).toContain("&[aria-disabled='true']{opacity:0.5;cursor:not-allowed;}".replace('&', ''));
    expect(css).toContain(':hover:not(:disabled):not([aria-disabled=\'true\'])');
  });

  it('preserves the global Blueprint Cobalt :focus-visible outline', () => {
    const itemCss = cssOf(<DropdownItem>Editar</DropdownItem>);
    expect(itemCss).not.toContain('outline:none');
    expect(itemCss).toContain(':focus-visible{background:#1c222b;}');

    const globalCss = cssOf(<GlobalStyles />);
    expect(globalCss).toContain(':focus-visible{outline:2px solid #6c8cff;outline-offset:2px;}');
  });
});
