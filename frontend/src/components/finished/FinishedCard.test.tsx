import { screen } from '@testing-library/react';
import { makeCard } from '../../test/factories';
import { renderWithProviders, setupUser } from '../../test/utils';
import { FinishedCard } from './FinishedCard';

const archivedCard = makeCard({
  key: 'DE-42',
  title: 'Entregar a grade de finalizados',
  is_archived: true,
  archived_at: '2026-12-01T13:45:00Z',
});

/** Expected pt-BR short date/time in the browser timezone, computed without the function under test. */
function expectedFinishDate(iso: string): string {
  const date = new Date(iso);
  const two = (value: number) => String(value).padStart(2, '0');
  return `${two(date.getDate())}/${two(date.getMonth() + 1)}/${date.getFullYear()}, ${two(date.getHours())}:${two(date.getMinutes())}`;
}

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
    expect(button).toHaveTextContent(`Finalizado em ${expectedFinishDate('2026-12-01T13:45:00Z')}`);
    expect(button).toHaveTextContent(/Finalizado em \d{2}\/\d{2}\/\d{4}, \d{2}:\d{2}$/);
    expect(button.tagName).toBe('BUTTON');
    expect(button).toHaveAttribute('type', 'button');
  });

  it('shows an em dash when the completion date is missing', () => {
    renderWithProviders(
      <ul>
        <FinishedCard card={{ ...archivedCard, archived_at: null }} onOpen={() => {}} />
      </ul>,
    );
    expect(screen.getByRole('button', { name: /DE-42/ })).toHaveTextContent('Finalizado em —');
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
