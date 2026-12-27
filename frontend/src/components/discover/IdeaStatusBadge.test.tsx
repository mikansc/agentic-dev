import { screen } from '@testing-library/react';
import { describe, expect, it } from 'vitest';
import { renderWithProviders } from '../../test/utils';
import type { IdeaStatus } from '../../types/api';
import { IdeaStatusBadge } from './IdeaStatusBadge';

describe('IdeaStatusBadge', () => {
  it.each<[IdeaStatus, string]>([
    ['awaiting', 'Aguardando refinamento'],
    ['refining', 'Em refinamento'],
    ['closed', 'Fechada'],
    ['discarded', 'Descartada'],
  ])('labels %s as "%s"', (status, label) => {
    renderWithProviders(<IdeaStatusBadge status={status} />);
    expect(screen.getByText(label)).toHaveAttribute('data-status', status);
  });

  it('gives the awaiting stage a color of its own, apart from the refining one', () => {
    renderWithProviders(
      <>
        <IdeaStatusBadge status="awaiting" />
        <IdeaStatusBadge status="refining" />
      </>,
    );
    const color = (label: string) => getComputedStyle(screen.getByText(label)).color;
    expect(color('Aguardando refinamento')).not.toBe(color('Em refinamento'));
  });
});
