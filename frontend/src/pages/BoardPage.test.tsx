import { screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { describe, expect, it, vi } from 'vitest';
import { api } from '../services/api';
import { emptyPipeline, renderWithProviders, withProject } from '../test/utils';
import { BoardPage } from './BoardPage';

describe('BoardPage', () => {
  it('offers a new card button even on an empty board', async () => {
    vi.spyOn(api, 'getBoard').mockResolvedValue([]);
    vi.spyOn(api, 'getPipeline').mockResolvedValue(emptyPipeline());
    vi.spyOn(api, 'listDeliveries').mockResolvedValue([]);
    renderWithProviders(withProject(<BoardPage />), { route: '/projects/p1/board' });

    await userEvent.click(await screen.findByRole('button', { name: /novo card/i }));
    expect(screen.getByRole('heading', { name: 'Novo card' })).toBeInTheDocument();
  });
});
