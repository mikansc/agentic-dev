import { screen } from '@testing-library/react';
import { describe, expect, it, vi } from 'vitest';
import { api } from '../../services/api';
import { apiError } from '../../test/errors';
import { makeMe } from '../../test/factories';
import { RouterHarness } from '../../test/router';
import { renderWithProviders } from '../../test/utils';
import { AgentCatalog } from '../agents/AgentCatalog';
import { CardChain } from '../runs/CardChain';

// Issue #469: query failures shown with <ErrorText>{errorMessage(...)}</ErrorText> must be announced (role="alert").
describe('API query failures are announced to screen readers', () => {
  it('CardChain announces a failed chain query', async () => {
    vi.spyOn(api, 'getCardChain').mockRejectedValue(apiError(500, 'boom', 'Falha ao carregar a cadeia'));
    renderWithProviders(<CardChain cardId="card-1" projectId="p1" />);

    const message = await screen.findByText('Falha ao carregar a cadeia');
    expect(message.closest('[role="alert"], [role="status"], [aria-live]')).not.toBeNull();
  });

  it('AgentCatalog announces a failed agents query', async () => {
    vi.spyOn(api, 'getMe').mockResolvedValue(makeMe());
    vi.spyOn(api, 'listAgentTags').mockResolvedValue([]);
    vi.spyOn(api, 'listAgents').mockRejectedValue(apiError(500, 'boom', 'Falha ao listar agentes'));
    renderWithProviders(<RouterHarness route={'/projects/project-1/settings/agents'}><AgentCatalog projectId="project-1" /></RouterHarness>);

    const message = await screen.findByText('Falha ao listar agentes');
    expect(message.closest('[role="alert"], [role="status"], [aria-live]')).not.toBeNull();
  });
});
