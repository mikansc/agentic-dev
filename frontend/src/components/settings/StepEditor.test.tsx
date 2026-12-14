import { screen } from '@testing-library/react';
import { describe, expect, it, vi } from 'vitest';
import { makeAgent, makeModel, renderWithProviders, setupUser } from '../../test/utils';
import type { Agent } from '../../types/api';
import { StepEditor, type StepDraft } from './StepEditor';

function renderStep(agent: Agent, index = 0, onChange = vi.fn()) {
  const step: StepDraft = { uid: 's1', agent_id: agent.id, chain_previous: false };
  renderWithProviders(
    <StepEditor
      step={step}
      index={index}
      agents={[agent]}
      onChange={onChange}
      onRemove={vi.fn()}
      onOpenAgent={vi.fn()}
    />,
  );
  return { onChange, step };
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

  it('keeps the drag handle accessible and the agent selection', () => {
    renderStep(makeAgent({ id: 'a1', name: 'Reviewer' }));

    expect(screen.getByRole('button', { name: 'Reordenar Reviewer' })).toBeInTheDocument();
    expect(screen.getByRole('combobox', { name: 'Agente do passo 1' })).toHaveValue('a1');
    expect(screen.getByRole('button', { name: 'Abrir Reviewer' })).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Remover Reviewer' })).toBeInTheDocument();
  });

  it('hides the chain checkbox on the first step', () => {
    renderStep(makeAgent(), 0);

    expect(screen.queryByRole('checkbox', { name: /Usar resposta do passo anterior/ })).not.toBeInTheDocument();
  });

  it('toggles chaining on later steps', async () => {
    const { onChange, step } = renderStep(makeAgent(), 1);

    const user = setupUser();
    const chain = screen.getByRole('checkbox', { name: 'Usar resposta do passo anterior no passo 2' });
    expect(chain).not.toBeChecked();
    await user.click(chain);

    expect(onChange).toHaveBeenCalledWith({ ...step, chain_previous: true });
  });
});
