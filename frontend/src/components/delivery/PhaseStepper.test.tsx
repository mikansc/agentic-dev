import { screen } from '@testing-library/react';
import { describe, expect, it } from 'vitest';
import { renderWithProviders } from '../../test/utils';
import type { ProjectPhase } from '../../types/api';
import { PhaseStepper } from './PhaseStepper';

const phases = [
  { key: 'discovery', name: 'Discovery' },
  { key: 'technical_studies', name: 'Estudos técnicos' },
] as ProjectPhase[];

describe('PhaseStepper', () => {
  it('marks the phase waiting for a runner slot with its queue position (feature 028)', () => {
    renderWithProviders(
      <PhaseStepper
        phases={phases}
        current="discovery"
        selected="discovery"
        onSelect={() => {}}
        stages={[{ phase: 'discovery', status: 'waiting_slot' }]}
        queuePositionOf={() => 3}
      />,
    );
    const step = screen.getByRole('button', { name: /Discovery/ });
    expect(step).toHaveAccessibleDescription('Aguardando vaga — posição 3 na fila');
    expect(screen.getByRole('button', { name: /Estudos técnicos/ })).not.toHaveAccessibleDescription(/Aguardando/);
  });

  it('shows nothing extra without waiting phases', () => {
    renderWithProviders(<PhaseStepper phases={phases} current="discovery" selected="discovery" onSelect={() => {}} />);
    expect(screen.queryByText(/Aguardando vaga/)).not.toBeInTheDocument();
  });
});
