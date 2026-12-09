import { screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { makeBoard, renderWithProviders } from '../../test/utils';
import { BoardSelector, boardLabel } from './BoardSelector';

const boards = [
  makeBoard({ id: 'b1', name: 'Kanban - Demo', is_default: true }),
  makeBoard({ id: 'b2', name: 'Speckit', is_default: false }),
];

describe('BoardSelector', () => {
  it('shows the board name without the project name, and "padrão" as a separate marker', async () => {
    renderWithProviders(<BoardSelector boards={boards} value="b1" onChange={() => {}} projectName="Demo" />);
    expect(screen.getByRole('button', { name: 'Quadro' })).toHaveTextContent('Kanban');
    await userEvent.click(screen.getByRole('button', { name: 'Quadro' }));
    expect(screen.getByText('padrão')).toBeInTheDocument();
  });

  it('selects a board by pointer', async () => {
    const onChange = vi.fn();
    renderWithProviders(<BoardSelector boards={boards} value="b1" onChange={onChange} projectName="Demo" />);
    await userEvent.click(screen.getByRole('button', { name: 'Quadro' }));
    await userEvent.click(screen.getByRole('option', { name: /Speckit/ }));
    expect(onChange).toHaveBeenCalledWith(boards[1]);
  });

  it('boardLabel strips the project name from the board name (FR-008)', () => {
    expect(boardLabel('Kanban - Demo', 'Demo')).toBe('Kanban');
    expect(boardLabel('Speckit', 'Demo')).toBe('Speckit');
  });
});
