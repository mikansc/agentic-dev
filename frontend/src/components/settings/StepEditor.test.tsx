import { screen } from '@testing-library/react';
import { describe, expect, it, vi } from 'vitest';
import { makeAgent, makeModel, renderWithProviders } from '../../test/utils';
import type { Agent } from '../../types/api';
import { StepEditor } from './StepEditor';

function renderStep(agent: Agent) {
  renderWithProviders(
    <StepEditor
      step={{ uid: 's1', agent_id: agent.id, chain_previous: false }}
      index={0}
      agents={[agent]}
      onChange={vi.fn()}
      onRemove={vi.fn()}
      onOpenAgent={vi.fn()}
    />,
  );
}

describe('StepEditor', () => {
  it('shows the title of the agent model', () => {
    renderStep(makeAgent({ skills: ['git'], model: makeModel({ title: 'Sonnet Rápido', identifier: 'claude-sonnet-5-5' }) }));
    expect(screen.getByText('Sonnet Rápido · git')).toBeInTheDocument();
    expect(screen.queryByText(/claude-sonnet-5-5/)).not.toBeInTheDocument();
  });

  it('shows the default label for an agent without a model', () => {
    renderStep(makeAgent({ skills: [], model: null }));
    expect(screen.getByText('modelo padrão')).toBeInTheDocument();
  });
});
