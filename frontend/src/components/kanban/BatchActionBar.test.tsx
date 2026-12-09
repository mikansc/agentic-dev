import { screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { makeBoardColumns, renderWithProviders } from '../../test/utils';
import { BatchActionBar } from './BatchActionBar';

const columns = makeBoardColumns().columns;

function render(overrides: Partial<Parameters<typeof BatchActionBar>[0]> = {}) {
  return renderWithProviders(
    <BatchActionBar
      count={2}
      columns={columns}
      onConfirmMove={() => {}}
      onRun={() => {}}
      onCancel={() => {}}
      onClear={() => {}}
      {...overrides}
    />,
  );
}

describe('BatchActionBar', () => {
  it('runs the selection without a confirmation', async () => {
    const onRun = vi.fn();
    render({ onRun });
    const bar = screen.getByRole('toolbar', { name: 'Ações em lote' });
    expect(bar).toHaveTextContent('2 selecionado');
    await userEvent.click(screen.getByRole('button', { name: 'Executar' }));
    expect(onRun).toHaveBeenCalled();
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
  });

  it('asks for confirmation naming the dispatch before a batch move', async () => {
    const onConfirmMove = vi.fn();
    render({ count: 3, onConfirmMove });
    await userEvent.selectOptions(screen.getByLabelText('Coluna de destino'), 'doing');
    await userEvent.click(screen.getByRole('button', { name: 'Mover' }));
    const dialog = await screen.findByRole('dialog');
    expect(within(dialog).getByText(/dispara os agentes/)).toBeInTheDocument();
    await userEvent.click(within(dialog).getByRole('button', { name: 'Mover e disparar' }));
    expect(onConfirmMove).toHaveBeenCalledWith('doing');
  });

  it('renders nothing without a selection', () => {
    render({ count: 0 });
    expect(screen.queryByRole('toolbar')).not.toBeInTheDocument();
  });

  it('offers a select-all affordance (FR-017)', async () => {
    const onSelectAll = vi.fn();
    render({ onSelectAll });
    await userEvent.click(screen.getByRole('button', { name: 'Selecionar todos' }));
    expect(onSelectAll).toHaveBeenCalled();
  });
});
