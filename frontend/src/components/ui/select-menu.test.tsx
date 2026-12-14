import { screen, within } from '@testing-library/react';
import { renderWithProviders, setupUser } from '../../test/utils';
import { SelectMenu } from './select-menu';

let user: ReturnType<typeof setupUser>;

beforeEach(() => {
  user = setupUser();
});

const options = [
  { value: 'a', label: 'Kanban', description: 'padrão' },
  { value: 'b', label: 'Speckit' },
];

const pinnedOptions = [
  { value: '', label: 'Todos os épicos', pinned: true },
  { value: 'a', label: 'Kanban' },
  { value: 'b', label: 'Speckit' },
];

describe('SelectMenu', () => {
  it('shows the selected label and opens a listbox on click', async () => {
    renderWithProviders(<SelectMenu value="a" options={options} onChange={() => {}} ariaLabel="Quadro" />);
    const trigger = screen.getByRole('button', { name: 'Quadro' });
    expect(trigger).toHaveTextContent('Kanban');
    expect(trigger).toHaveAttribute('title', 'Kanban');
    await user.click(trigger);
    const list = screen.getByRole('listbox', { name: 'Quadro' });
    expect(within(list).getByRole('option', { name: /Speckit/ })).toBeInTheDocument();
    expect(within(list).getByText('padrão')).toBeInTheDocument();
  });

  it('selects an option and closes', async () => {
    const onChange = vi.fn();
    renderWithProviders(<SelectMenu value="a" options={options} onChange={onChange} ariaLabel="Quadro" />);
    await user.click(screen.getByRole('button', { name: 'Quadro' }));
    await user.click(screen.getByRole('option', { name: /Speckit/ }));
    expect(onChange).toHaveBeenCalledWith('b');
    expect(screen.queryByRole('listbox')).not.toBeInTheDocument();
  });

  it('closes on Escape and restores focus to the trigger', async () => {
    renderWithProviders(<SelectMenu value="a" options={options} onChange={() => {}} ariaLabel="Quadro" />);
    const trigger = screen.getByRole('button', { name: 'Quadro' });
    await user.click(trigger);
    await user.keyboard('{Escape}');
    expect(screen.queryByRole('listbox')).not.toBeInTheDocument();
    expect(trigger).toHaveFocus();
  });

  it('filters options when searchable', async () => {
    renderWithProviders(
      <SelectMenu value="a" options={options} onChange={() => {}} ariaLabel="Épico" searchable />,
    );
    await user.click(screen.getByRole('button', { name: 'Épico' }));
    expect(screen.getByPlaceholderText('Buscar…')).toBeInTheDocument();
    await user.type(screen.getByLabelText('Buscar em Épico'), 'speck');
    expect(screen.getByRole('option', { name: /Speckit/ })).toBeInTheDocument();
    expect(screen.queryByRole('option', { name: /Kanban/ })).not.toBeInTheDocument();
  });

  it('keeps a pinned option visible while searching, reporting no match as status', async () => {
    const onChange = vi.fn();
    renderWithProviders(
      <SelectMenu
        value=""
        options={pinnedOptions}
        onChange={onChange}
        ariaLabel="Épico"
        searchable
        emptyMessage="Nenhum épico encontrado"
      />,
    );
    await user.click(screen.getByRole('button', { name: 'Épico' }));
    const search = screen.getByRole('searchbox', { name: 'Buscar em Épico' });

    await user.type(search, 'speck');
    expect(screen.getAllByRole('option').map((option) => option.textContent?.trim())).toEqual([
      'Todos os épicos',
      'Speckit',
    ]);
    expect(screen.queryByRole('status')).not.toBeInTheDocument();

    await user.clear(search);
    await user.type(search, 'inexistente');
    expect(screen.getAllByRole('option').map((option) => option.textContent?.trim())).toEqual(['Todos os épicos']);
    expect(screen.getByRole('status')).toHaveTextContent('Nenhum épico encontrado');

    await user.click(screen.getByRole('option', { name: 'Todos os épicos' }));
    expect(onChange).toHaveBeenCalledWith('');
  });

  it('shows the default empty message only when no non-pinned option matches', async () => {
    renderWithProviders(<SelectMenu value="a" options={options} onChange={() => {}} ariaLabel="Quadro" searchable />);
    await user.click(screen.getByRole('button', { name: 'Quadro' }));
    const search = screen.getByRole('searchbox', { name: 'Buscar em Quadro' });

    await user.type(search, 'inexistente');
    expect(screen.queryByRole('option')).not.toBeInTheDocument();
    expect(screen.getByRole('status')).toHaveTextContent('Nada encontrado');

    await user.clear(search);
    await user.type(search, '   ');
    expect(screen.getAllByRole('option')).toHaveLength(2);
    expect(screen.queryByRole('status')).not.toBeInTheDocument();
  });

  it('uses the configured search placeholder', async () => {
    renderWithProviders(
      <SelectMenu
        value="a"
        options={options}
        onChange={() => {}}
        ariaLabel="Épico"
        searchable
        searchPlaceholder="Buscar épico"
      />,
    );
    await user.click(screen.getByRole('button', { name: 'Épico' }));
    expect(screen.getByPlaceholderText('Buscar épico')).toBeInTheDocument();
  });

  it('falls back to the placeholder, in text and title, when the value is no longer an option', () => {
    renderWithProviders(
      <SelectMenu value="gone" options={options} onChange={() => {}} ariaLabel="Quadro" placeholder="Selecionar quadro" />,
    );
    const trigger = screen.getByRole('button', { name: 'Quadro' });
    expect(trigger).toHaveTextContent('Selecionar quadro');
    expect(trigger).toHaveAttribute('title', 'Selecionar quadro');
  });

  it('starts at the first/last option, wraps and returns to the search field', async () => {
    renderWithProviders(<SelectMenu value="a" options={options} onChange={() => {}} ariaLabel="Quadro" searchable />);
    await user.click(screen.getByRole('button', { name: 'Quadro' }));
    const search = screen.getByRole('searchbox', { name: 'Buscar em Quadro' });
    expect(search).toHaveFocus();

    await user.keyboard('{ArrowDown}');
    expect(screen.getByRole('option', { name: /Kanban/ })).toHaveFocus();
    await user.keyboard('{ArrowDown}');
    expect(screen.getByRole('option', { name: /Speckit/ })).toHaveFocus();
    await user.keyboard('{ArrowDown}');
    expect(screen.getByRole('option', { name: /Kanban/ })).toHaveFocus();
    await user.keyboard('{ArrowUp}');
    expect(search).toHaveFocus();
    await user.keyboard('{ArrowUp}');
    expect(screen.getByRole('option', { name: /Speckit/ })).toHaveFocus();
  });
});
