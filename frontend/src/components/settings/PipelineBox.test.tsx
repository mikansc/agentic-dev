import { screen } from '@testing-library/react';
import { describe, expect, it, vi } from 'vitest';
import { makeAgent } from '../../test/factories';
import { renderWithProviders, setupUser } from '../../test/utils';
import { StepList } from './PipelineBox';
import type { StepDraft } from './StepEditor';

const agents = [
  makeAgent({ id: 'a1', name: 'Dev' }),
  makeAgent({ id: 'a2', name: 'Reviewer', skills: [], model: null }),
];

function step(uid: string, agent_id: string, chain_previous = false): StepDraft {
  return { uid, agent_id, chain_previous };
}

function render(entries: StepDraft[], onChange = vi.fn(), availableAgents = agents) {
  renderWithProviders(
    <StepList entries={entries} agents={availableAgents} onChange={onChange} onOpenAgents={vi.fn()} />,
  );
  return { onChange, user: setupUser() };
}

describe('StepList', () => {
  it('renders the steps as an ordered list with their agent selection', () => {
    render([step('s1', 'a1'), step('s2', 'a2')]);

    expect(screen.getAllByRole('listitem')).toHaveLength(2);
    expect(screen.getByRole('combobox', { name: 'Agente do passo 1' })).toHaveValue('a1');
    expect(screen.getByRole('combobox', { name: 'Agente do passo 2' })).toHaveValue('a2');
  });

  it('adds a step with the first agent when the button is pressed', async () => {
    const { onChange, user } = render([step('s1', 'a1')]);

    await user.click(screen.getByRole('button', { name: /Passo/ }));

    expect(onChange).toHaveBeenCalledTimes(1);
    const next = onChange.mock.calls[0]![0] as StepDraft[];
    expect(next).toHaveLength(2);
    expect(next[1]).toMatchObject({ agent_id: 'a1', chain_previous: false });
    expect(next[1]!.uid).toMatch(/^a\d+$/);
  });

  it('removes the step it owns', async () => {
    const { onChange, user } = render([step('s1', 'a1'), step('s2', 'a2')]);

    await user.click(screen.getByRole('button', { name: 'Remover Dev' }));

    expect(onChange).toHaveBeenCalledWith([step('s2', 'a2')]);
  });

  it('says when there is no step and disables adding without agents', () => {
    render([], vi.fn(), []);

    expect(screen.getByText('Nenhum passo — a etapa não dispara execução.')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: /Passo/ })).toBeDisabled();
  });
});
