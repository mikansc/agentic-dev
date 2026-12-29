import { render, screen, within } from '@testing-library/react';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { useLocation } from 'react-router';
import { RouterHarness } from '../../test/router';
import { ThemeProvider } from 'styled-components';
import { useCommandPalette } from '../../hooks/useCommandPalette';
import { TEMPLATES_CREATE_LABEL } from '../../routes/paths';
import { api } from '../../services/api';
import { theme } from '../../styles/theme';
import { makeProject } from '../../test/factories';
import { LocationProbe } from '../../test/location';
import { setupUser } from '../../test/utils';
import { CommandPalette } from './CommandPalette';
import { ShellContext, type ShellValue } from './ShellContext';

let user: ReturnType<typeof setupUser>;

beforeEach(() => {
  user = setupUser();
});

function makeShell(overrides: Partial<ShellValue> = {}): ShellValue {
  return {
    setProjectStatus: () => {},
    openAllProjects: () => {},
    openCreateProject: () => {},
    commands: [],
    registerCommands: () => () => {},
    ...overrides,
  };
}

function Harness() {
  const { open, setOpen } = useCommandPalette();
  return (
    <div>
      <button type="button" onClick={() => setOpen(true)}>
        abrir
      </button>
      <input aria-label="texto" />
      <CommandPalette open={open} onClose={() => setOpen(false)} />
      <LocationProbe />
    </div>
  );
}

function LocationDisplay() {
  const { pathname } = useLocation();
  return <div data-testid="location-pathname">{pathname}</div>;
}

function renderPalette(shell: ShellValue = makeShell()) {
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <ThemeProvider theme={theme}>
        <ShellContext.Provider value={shell}>
          <RouterHarness route={'/'}>
            <Harness />
            <LocationDisplay />
          </RouterHarness>
        </ShellContext.Provider>
      </ThemeProvider>
    </QueryClientProvider>,
  );
}

describe('CommandPalette', () => {
  beforeEach(() => {
    vi.spyOn(api, 'listProjects').mockResolvedValue([makeProject({ id: 'p1', name: 'Alpha' })]);
  });
  afterEach(() => vi.restoreAllMocks());

  it('opens with Cmd/Ctrl-K and shows projects and contributed commands', async () => {
    renderPalette(makeShell({ commands: [{ id: 'x', label: 'Novo card', run: () => {} }] }));
    await user.keyboard('{Meta>}k{/Meta}');
    const dialog = await screen.findByRole('dialog', { name: 'Paleta de comandos' });
    expect(within(dialog).getByRole('option', { name: /Alpha/ })).toBeInTheDocument();
    expect(within(dialog).getByRole('option', { name: /Novo card/ })).toBeInTheDocument();
  });

  it('runs a contributed command on Enter', async () => {
    const run = vi.fn();
    renderPalette(makeShell({ commands: [{ id: 'x', label: 'Executar seleção', run }] }));
    await user.keyboard('{Meta>}k{/Meta}');
    await user.type(await screen.findByLabelText('Buscar e executar comandos'), 'executar');
    await user.keyboard('{Enter}');
    expect(run).toHaveBeenCalled();
  });

  it('traps focus and announces the active option', async () => {
    renderPalette();
    await user.keyboard('{Meta>}k{/Meta}');
    const input = await screen.findByLabelText('Buscar e executar comandos');
    expect(input).toHaveAttribute('aria-activedescendant');
    await user.tab();
    expect(input).toHaveFocus();
  });

  it('uses the top-aligned shared backdrop and lists the results as listbox items', async () => {
    renderPalette();
    await user.keyboard('{Meta>}k{/Meta}');
    const dialog = await screen.findByRole('dialog', { name: 'Paleta de comandos' });
    const backdrop = dialog.parentElement!;

    expect(getComputedStyle(backdrop).paddingTop).toBe('12vh');
    expect(getComputedStyle(dialog).maxWidth).toBe('560px');
    expect(within(dialog).getAllByRole('option')[0]!.tagName).toBe('LI');
  });

  it('offers the template creation shortcut and navigates to /templates', async () => {
    renderPalette();
    await user.keyboard('{Meta>}k{/Meta}');
    await user.type(await screen.findByLabelText('Buscar e executar comandos'), 'template');
    const option = await screen.findByRole('option', { name: /Templates/ });
    expect(option).toHaveTextContent(TEMPLATES_CREATE_LABEL);
    await user.keyboard('{Enter}');
    expect(screen.getByTestId('location').textContent).toBe('/templates');
  });

  it('closes on Escape', async () => {
    renderPalette();
    await user.click(screen.getByRole('button', { name: 'abrir' }));
    await screen.findByRole('dialog', { name: 'Paleta de comandos' });
    await user.keyboard('{Escape}');
    expect(screen.queryByRole('dialog', { name: 'Paleta de comandos' })).not.toBeInTheDocument();
  });

  it('navigates to /notes when selecting "Notas"', async () => {
    renderPalette();
    await user.keyboard('{Meta>}k{/Meta}');
    await user.type(await screen.findByLabelText('Buscar e executar comandos'), 'Notas');
    await user.keyboard('{Enter}');
    expect(screen.getByTestId('location-pathname')).toHaveTextContent('/notes');
  });
});
