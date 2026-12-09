import { screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { useCommandPalette } from '../../hooks/useCommandPalette';
import { api } from '../../services/api';
import { makeProject, renderWithProviders } from '../../test/utils';
import { CommandPalette } from './CommandPalette';

function Harness() {
  const { open, setOpen } = useCommandPalette();
  return (
    <div>
      <button type="button" onClick={() => setOpen(true)}>
        abrir
      </button>
      <input aria-label="texto" />
      <CommandPalette open={open} onClose={() => setOpen(false)} />
    </div>
  );
}

describe('CommandPalette', () => {
  beforeEach(() => {
    vi.spyOn(api, 'listProjects').mockResolvedValue([makeProject({ id: 'p1', name: 'Alpha' })]);
  });
  afterEach(() => vi.restoreAllMocks());

  it('opens with Cmd/Ctrl-K and navigates to the chosen project', async () => {
    renderWithProviders(<Harness />, { route: '/' });
    await userEvent.keyboard('{Meta>}k{/Meta}');
    const dialog = await screen.findByRole('dialog', { name: 'Paleta de comandos' });
    expect(within(dialog).getByRole('option', { name: /Alpha/ })).toBeInTheDocument();
    await userEvent.click(within(dialog).getByRole('option', { name: /Alpha/ }));
    expect(screen.getByTestId('location')).toHaveTextContent('/projects/p1/board');
  });

  it('filters by typing and navigates with Enter', async () => {
    renderWithProviders(<Harness />, { route: '/' });
    await userEvent.click(screen.getByRole('button', { name: 'abrir' }));
    await userEvent.type(screen.getByLabelText('Buscar'), 'runner');
    await userEvent.keyboard('{Enter}');
    expect(screen.getByTestId('location')).toHaveTextContent('/runner');
  });

  it('stays closed while a bare key is typed into a text field', async () => {
    renderWithProviders(<Harness />, { route: '/' });
    await userEvent.click(screen.getByLabelText('texto'));
    await userEvent.keyboard('k');
    expect(screen.queryByRole('dialog', { name: 'Paleta de comandos' })).not.toBeInTheDocument();
  });

  it('closes on Escape', async () => {
    renderWithProviders(<Harness />, { route: '/' });
    await userEvent.click(screen.getByRole('button', { name: 'abrir' }));
    await screen.findByRole('dialog', { name: 'Paleta de comandos' });
    await userEvent.keyboard('{Escape}');
    expect(screen.queryByRole('dialog', { name: 'Paleta de comandos' })).not.toBeInTheDocument();
  });
});
