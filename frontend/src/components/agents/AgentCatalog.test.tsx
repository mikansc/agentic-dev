import { screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { AxiosError, AxiosHeaders } from 'axios';
import { describe, expect, it, vi } from 'vitest';
import { api } from '../../services/api';
import { makeAgent, renderWithProviders } from '../../test/utils';
import { AgentCatalog } from './AgentCatalog';

function apiError(status: number, data: object): AxiosError {
  const config = { headers: new AxiosHeaders() };
  return new AxiosError('Request failed', 'ERR_BAD_REQUEST', config, null, {
    status,
    statusText: '',
    headers: {},
    config,
    data,
  });
}

describe('AgentCatalog', () => {
  it('lists agents and flags the ones that can write', async () => {
    vi.spyOn(api, 'listAgents').mockResolvedValue([
      makeAgent({ id: 'a', name: 'Dev', can_write: true, usage_count: 2 }),
      makeAgent({ id: 'b', name: 'Reviewer' }),
    ]);
    renderWithProviders(<AgentCatalog projectId="p1" />);

    const dev = await screen.findByTestId('agent-Dev');
    expect(within(dev).getByText('pode gravar')).toBeInTheDocument();
    expect(within(dev).getByText(/usado em 2 passos/)).toBeInTheDocument();
    expect(within(screen.getByTestId('agent-Reviewer')).queryByText('pode gravar')).not.toBeInTheDocument();
  });

  it('creates an agent with write access off by default', async () => {
    vi.spyOn(api, 'listAgents').mockResolvedValue([]);
    const create = vi.spyOn(api, 'createAgent').mockResolvedValue({ ...makeAgent(), usages: [] });
    renderWithProviders(<AgentCatalog projectId="p1" />);

    await userEvent.click(await screen.findByRole('button', { name: /novo agente/i }));
    expect(screen.getByLabelText('Pode gravar no repositório')).not.toBeChecked();
    await userEvent.type(screen.getByLabelText('Nome'), 'Analyst');
    await userEvent.type(screen.getByLabelText('Prompt'), 'Gather requirements');
    await userEvent.type(screen.getByLabelText(/skills/i), 'docs, search');
    await userEvent.click(screen.getByRole('button', { name: /salvar agente/i }));

    expect(create).toHaveBeenCalledWith('p1', {
      name: 'Analyst',
      description: '',
      model: null,
      prompt: 'Gather requirements',
      skills: ['docs', 'search'],
      command: null,
      can_write: false,
    });
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
  });

  it('shows a duplicate-name error inside the form', async () => {
    vi.spyOn(api, 'listAgents').mockResolvedValue([]);
    vi.spyOn(api, 'createAgent').mockRejectedValue(apiError(409, { detail: 'Agent name already in use', code: 'conflict' }));
    renderWithProviders(<AgentCatalog projectId="p1" />);

    await userEvent.click(await screen.findByRole('button', { name: /novo agente/i }));
    await userEvent.type(screen.getByLabelText('Nome'), 'Reviewer');
    await userEvent.type(screen.getByLabelText('Prompt'), 'x');
    await userEvent.click(screen.getByRole('button', { name: /salvar agente/i }));

    expect(await within(screen.getByRole('dialog')).findByRole('alert')).toHaveTextContent('Agent name already in use');
  });

  it('explains where an agent is used when deletion is blocked', async () => {
    vi.spyOn(api, 'listAgents').mockResolvedValue([makeAgent({ id: 'a', name: 'Reviewer', usage_count: 2 })]);
    vi.spyOn(api, 'deleteAgent').mockRejectedValue(
      apiError(409, {
        detail: 'Agent is used by pipelines',
        code: 'conflict',
        usages: [
          { scope: 'phase', target: 'discovery', target_name: 'Discovery', position: 0 },
          { scope: 'column', target: 'review', target_name: 'review', position: 1 },
        ],
      }),
    );
    renderWithProviders(<AgentCatalog projectId="p1" />);

    await userEvent.click(await screen.findByRole('button', { name: 'Excluir Reviewer' }));
    expect(await screen.findByRole('alert')).toHaveTextContent('usado em Discovery #1, Review #2');
  });
});
