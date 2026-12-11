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

describe('SelectMenu', () => {
  it('shows the selected label and opens a listbox on click', async () => {
    renderWithProviders(<SelectMenu value="a" options={options} onChange={() => {}} ariaLabel="Quadro" />);
    expect(screen.getByRole('button', { name: 'Quadro' })).toHaveTextContent('Kanban');
    await user.click(screen.getByRole('button', { name: 'Quadro' }));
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
    await user.type(screen.getByLabelText('Buscar em Épico'), 'speck');
    expect(screen.getByRole('option', { name: /Speckit/ })).toBeInTheDocument();
    expect(screen.queryByRole('option', { name: /Kanban/ })).not.toBeInTheDocument();
  });
});
