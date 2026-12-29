import { screen, waitFor } from '@testing-library/react';
import { api } from '../services/api';
import { makeAppSettings, makeProject, makeProjectRepository } from '../test/factories';
import { renderWithProviders, withProject } from '../test/utils';
import { makeAgentCallPage, makeHandoffMetrics, makeUsageSummary } from '../test/usage';
import { SettingsPage } from './SettingsPage';

vi.mock('../components/usage/UsageChart', () => ({ default: () => <div data-testid="usage-chart" /> }));

const project = makeProject({ id: 'p1', name: 'Alpha' });

describe('SettingsPage', () => {
  beforeEach(() => {
    vi.spyOn(api, 'listProjectRepositories').mockResolvedValue([makeProjectRepository()]);
    vi.spyOn(api, 'getProjectClonesGrouped').mockResolvedValue({ machines: [], repositories: [] });
    vi.spyOn(api, 'getSettings').mockResolvedValue(makeAppSettings({ instance_name: 'Agentic Dev' }));
    vi.spyOn(api, 'getUsageAgents').mockResolvedValue([]);
    vi.spyOn(api, 'getUsageSummary').mockResolvedValue(makeUsageSummary());
    vi.spyOn(api, 'getHandoffMetrics').mockResolvedValue(makeHandoffMetrics());
    vi.spyOn(api, 'getAgentCallGroups').mockResolvedValue({ items: [] });
    vi.spyOn(api, 'getAgentCalls').mockResolvedValue(makeAgentCallPage({ items: [] }));
    vi.spyOn(api, 'listEpics').mockResolvedValue([]);
    vi.spyOn(api, 'listArchivedEpics').mockResolvedValue([]);
    vi.spyOn(api, 'getProjectClones').mockResolvedValue([]);
  });
  afterEach(() => vi.restoreAllMocks());

  // Geral and Consumo are pages of the properties sidebar (feature 026): no tabs, and leaving
  // Geral unmounts its form, so unsaved edits do not survive the switch.
  it('shows the general page without loading usage', async () => {
    renderWithProviders(withProject(<SettingsPage page="general" />, project), { route: '/projects/p1/settings' });
    expect(screen.queryByRole('tablist')).not.toBeInTheDocument();
    expect(screen.getByRole('heading', { name: 'Configurações do projeto' })).toBeVisible();
    await waitFor(() => expect(document.title).toBe('Geral · Alpha · Agentic Dev'));
    expect(api.getUsageSummary).not.toHaveBeenCalled();
    expect(api.getUsageAgents).not.toHaveBeenCalled();
  });

  it('shows the project usage on the usage page', async () => {
    renderWithProviders(withProject(<SettingsPage page="usage" />, project), { route: '/projects/p1/settings/usage' });
    expect(await screen.findByRole('region', { name: 'Runs' })).toBeInTheDocument();
    expect(api.getUsageSummary).toHaveBeenCalledWith(expect.objectContaining({ project_id: 'p1' }));
    expect(screen.queryByRole('heading', { name: 'Configurações do projeto' })).not.toBeInTheDocument();
    await waitFor(() => expect(document.title).toBe('Consumo · Alpha · Agentic Dev'));
  });
});
