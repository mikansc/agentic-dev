import { screen } from '@testing-library/react';
import { makeCard } from '../../test/factories';
import { renderWithProviders, setupUser } from '../../test/utils';
import { FinishedCard, formatFinishedAt } from './FinishedCard';

const archivedCard = makeCard({
  key: 'DE-42',
  title: 'Entregar a grade de finalizados',
  is_archived: true,
  archived_at: '2026-12-01T13:45:00Z',
});

describe('FinishedCard', () => {
  const user = setupUser();

  it('shows key, title and the completion date in pt-BR', () => {
    renderWithProviders(
      <ul>
        <FinishedCard card={archivedCard} onOpen={() => {}} />
      </ul>,
    );
    const button = screen.getByRole('button', { name: /DE-42/ });
    expect(button).toHaveTextContent('DE-42');
    expect(button).toHaveTextContent('Entregar a grade de finalizados');
    expect(button).toHaveTextContent(`Finalizado em ${formatFinishedAt('2026-12-01T13:45:00Z')}`);
    expect(button.tagName).toBe('BUTTON');
    expect(button).toHaveAttribute('type', 'button');
  });

  it('opens the card on click, receiving focus first', async () => {
    const onOpen = vi.fn();
    renderWithProviders(
      <ul>
        <FinishedCard card={archivedCard} onOpen={onOpen} />
      </ul>,
    );
    const button = screen.getByRole('button', { name: /DE-42/ });
    await user.click(button);
    expect(onOpen).toHaveBeenCalledWith(archivedCard);
    expect(button).toHaveFocus();
  });

  it('opens the card with Enter and Space, like a native button', async () => {
    const onOpen = vi.fn();
    renderWithProviders(
      <ul>
        <FinishedCard card={archivedCard} onOpen={onOpen} />
      </ul>,
    );
    const button = screen.getByRole('button', { name: /DE-42/ });
    button.focus();
    await user.keyboard('{Enter}');
    await user.keyboard(' ');
    expect(onOpen).toHaveBeenCalledTimes(2);
    expect(onOpen).toHaveBeenNthCalledWith(1, archivedCard);
  });

  it('offers no checkbox, drag or card action button', () => {
    renderWithProviders(
      <ul>
        <FinishedCard card={archivedCard} onOpen={() => {}} />
      </ul>,
    );
    const button = screen.getByRole('button', { name: /DE-42/ });
    expect(button).not.toHaveAttribute('draggable');
    expect(screen.queryByRole('checkbox')).not.toBeInTheDocument();
    expect(screen.getAllByRole('button')).toHaveLength(1);
    expect(button).not.toHaveTextContent(/editar|excluir|mover|executar|arquivar/i);
  });
});
