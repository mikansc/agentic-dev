import { screen } from '@testing-library/react';
import { describe, expect, it, vi } from 'vitest';
import { renderWithProviders, setupUser } from '../../test/utils';
import { IdeaFilters } from './IdeaFilters';

function setup(status: Parameters<typeof IdeaFilters>[0]['filters']['status'] = []) {
  const onSearchChange = vi.fn();
  const onStatusChange = vi.fn();
  renderWithProviders(
    <IdeaFilters filters={{ q: '', status }} onSearchChange={onSearchChange} onStatusChange={onStatusChange} />,
  );
  return { onSearchChange, onStatusChange };
}

describe('IdeaFilters', () => {
  it('labels the search region, the field and the situation group', () => {
    setup();
    expect(screen.getByRole('search', { name: 'Filtros de ideias' })).toBeInTheDocument();
    expect(screen.getByRole('searchbox', { name: 'Buscar' })).toBeInTheDocument();
    expect(screen.getByRole('group', { name: 'Situação' })).toBeInTheDocument();
  });

  it('lists the four situations in the defined order', () => {
    setup();
    expect(screen.getAllByRole('checkbox').map((box) => box.closest('label')?.textContent)).toEqual([
      'Aguardando refinamento',
      'Em refinamento',
      'Fechada',
      'Descartada',
    ]);
  });

  it('reports the checked situations in order, using only the keyboard', async () => {
    const user = setupUser();
    const { onStatusChange } = setup(['closed']);
    await user.tab();
    await user.tab();
    expect(screen.getByRole('checkbox', { name: 'Aguardando refinamento' })).toHaveFocus();
    await user.keyboard(' ');
    expect(onStatusChange).toHaveBeenCalledWith(['closed', 'awaiting']);
  });

  it('unchecks a situation', async () => {
    const user = setupUser();
    const { onStatusChange } = setup(['awaiting', 'closed']);
    await user.click(screen.getByRole('checkbox', { name: 'Fechada' }));
    expect(onStatusChange).toHaveBeenCalledWith(['awaiting']);
  });

  it('reports what is typed in the search', async () => {
    const user = setupUser();
    const { onSearchChange } = setup();
    await user.type(screen.getByRole('searchbox', { name: 'Buscar' }), 'a');
    expect(onSearchChange).toHaveBeenCalledWith('a');
  });
});
