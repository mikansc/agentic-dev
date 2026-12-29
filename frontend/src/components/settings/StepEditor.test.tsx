import { screen, within } from '@testing-library/react';
import { describe, expect, it, vi } from 'vitest';
import { makeAgent, makeModel } from '../../test/factories';
import { renderWithProviders, setupUser } from '../../test/utils';
import type { Agent } from '../../types/api';
import { StepEditor, type StepDraft } from './StepEditor';

function renderStep(agent: Agent, index = 0, onChange = vi.fn(), agents: Agent[] = [agent]) {
  const step: StepDraft = { uid: 's1', agent_id: agent.id };
  renderWithProviders(
    <StepEditor
      step={step}
      index={index}
      agents={agents}
      onChange={onChange}
      onRemove={vi.fn()}
      projectId="p1"
    />,
  );
  return { onChange, step };
}

describe('StepEditor', () => {
  it('links the step to the agent edit URL when the agent id is a UUID', () => {
    const id = '3f2b8c1e-5a4d-4e6f-9b7a-1c2d3e4f5a6b';
    renderWithProviders(
      <StepEditor step={{ uid: 's1', agent_id: id }} index={0} agents={[makeAgent({ id, name: 'Reviewer' })]} onChange={vi.fn()} onRemove={vi.fn()} projectId="p1" />,
      { route: '/' },
    );
    expect(screen.getByRole('link', { name: 'Editar agente Reviewer' }).getAttribute('href')).toContain(`agent=${id}`);
  });

  it('keeps the shortcut disabled and the removed-agent option when the agent no longer exists', () => {
    renderWithProviders(
      <StepEditor step={{ uid: 's1', agent_id: '3f2b8c1e-5a4d-4e6f-9b7a-1c2d3e4f5a6b' }} index={0} agents={[]} onChange={vi.fn()} onRemove={vi.fn()} projectId="p1" />,
      { route: '/' },
    );
    expect(screen.queryByRole('link')).not.toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Editar agente' })).toBeDisabled();
    expect(screen.getByRole('option', { name: 'Agente removido — escolha outro' })).toBeInTheDocument();
  });

  it('shows the manifest warnings of the step without blocking its controls', () => {
    const agent = makeAgent({ id: 'a1', name: 'Reviewer' });
    const step: StepDraft = {
      uid: 's1',
      agent_id: 'a1',
      warnings: ['O comando fixo do agente "Reviewer" não usa {prompt}.'],
    };
    renderWithProviders(
      <StepEditor step={step} index={0} agents={[agent]} onChange={vi.fn()} onRemove={vi.fn()} projectId="p1" />,
    );
    expect(screen.getByText('O comando fixo do agente "Reviewer" não usa {prompt}.')).toBeInTheDocument();
    expect(screen.getByRole('combobox', { name: 'Agente do passo 1' })).toBeEnabled();
  });

  it('drops the warnings of the previous agent when the step agent changes', async () => {
    const first = makeAgent({ id: 'a1', name: 'Reviewer' });
    const second = makeAgent({ id: 'a2', name: 'Writer' });
    const onChange = vi.fn();
    const step: StepDraft = { uid: 's1', agent_id: 'a1', warnings: ['Alerta do Reviewer.'] };
    renderWithProviders(
      <StepEditor step={step} index={0} agents={[first, second]} onChange={onChange} onRemove={vi.fn()} projectId="p1" />,
    );
    await setupUser().selectOptions(screen.getByRole('combobox', { name: 'Agente do passo 1' }), 'a2');
    expect(onChange).toHaveBeenCalledWith(expect.objectContaining({ agent_id: 'a2', warnings: undefined }));
  });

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
    expect(screen.getByRole('button', { name: 'Editar agente Reviewer' })).toBeDisabled();
    expect(screen.getByRole('button', { name: 'Remover Reviewer' })).toBeInTheDocument();
  });

  it('never renders the legacy chain_previous checkbox', () => {
    renderStep(makeAgent(), 1);
    expect(screen.queryByRole('checkbox', { name: /Usar resposta do passo anterior/ })).not.toBeInTheDocument();
  });

  it('shows the agent manifest summary including scope and extras', () => {
    renderStep(
      makeAgent({
        context_manifest: {
          schema_version: 1,
          read: {
            card: true,
            epic: true,
            scope: true,
            source: 'previous_step',
            default_fields: ['summary', 'risks'],
            extras: ['notes'],
          },
          produce: {
            default_fields: ['summary'],
            extras: [{ key: 'report', description: 'Relatório', max_chars: 1000 }],
          },
        },
      }),
    );
    expect(
      screen.getByText(
        'Lê: card · épico · escopo · resumo, riscos (passo anterior) · extras: notes | Entrega: resumo, extra: report',
      ),
    ).toBeInTheDocument();
  });

  it('disambiguates local and global homonyms in the select and shows GlobalBadge only for global agents', async () => {
    const localRev = makeAgent({ id: 'local-rev', name: 'Reviewer', is_global: false });
    const globalRev = makeAgent({ id: 'global-rev', name: 'Reviewer', is_global: true, project_id: null, can_write: true });
    const onChange = vi.fn();

    renderStep(localRev, 0, onChange, [localRev, globalRev]);

    const select = screen.getByRole('combobox', { name: 'Agente do passo 1' });
    expect(within(select).getAllByRole('option').map((o) => o.textContent)).toEqual([
      'Reviewer',
      'Reviewer (Global)',
    ]);
    expect(screen.queryByText('Global')).not.toBeInTheDocument();

    const user = setupUser();
    await user.selectOptions(select, 'global-rev');
    expect(onChange).toHaveBeenCalledWith({ uid: 's1', agent_id: 'global-rev' });
  });

  it('shows GlobalBadge alongside CanWriteBadge when the selected agent is global', () => {
    const globalDev = makeAgent({
      id: 'global-dev',
      name: 'Backend Dev',
      is_global: true,
      project_id: null,
      can_write: true,
    });
    renderStep(globalDev, 0);

    expect(screen.getByText('Global')).toBeInTheDocument();
    expect(screen.getByText('pode gravar')).toBeInTheDocument();
  });
});
