import { screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { api } from '../services/api';
import { makeAppSettings, makeProject, renderWithProviders, withProject } from '../test/utils';
import { makeUsageSummary } from '../test/usage';
import { SettingsPage } from './SettingsPage';

vi.mock('../components/usage/UsageChart', () => ({ default: () => <div data-testid="usage-chart" /> }));

const project = makeProject({ id: 'p1', name: 'Alpha' });
const render = (route: string) =>
  renderWithProviders(withProject(<SettingsPage />, project), { route, path: '/projects/:projectId/settings/:tab?' });
const location = () => screen.getByTestId('location').textContent;

describe('SettingsPage', () => {
  beforeEach(() => {
    vi.spyOn(api, 'getSettings').mockResolvedValue(makeAppSettings({ instance_name: 'Agentic Dev' }));
    vi.spyOn(api, 'getUsageAgents').mockResolvedValue([]);
    vi.spyOn(api, 'getUsageSummary').mockResolvedValue(makeUsageSummary());
  });
  afterEach(() => vi.restoreAllMocks());

  it('opens on the general tab, without loading usage', async () => {
    render('/projects/p1/settings');
    const tabs = screen.getByRole('tablist', { name: 'Propriedades' });
    expect(tabs).toBeInTheDocument();
    const general = screen.getByRole('tab', { name: 'Geral' });
    expect(general).toHaveAttribute('aria-selected', 'true');
    expect(general).toHaveAttribute('href', '/projects/p1/settings');
    expect(screen.getByRole('tab', { name: 'Consumo' })).toHaveAttribute('href', '/projects/p1/settings/usage');
    expect(screen.getByRole('heading', { name: 'Configurações do projeto' })).toBeVisible();
    await waitFor(() => expect(document.title).toBe('Propriedades · Alpha · Agentic Dev'));
    expect(api.getUsageSummary).not.toHaveBeenCalled();
    expect(api.getUsageAgents).not.toHaveBeenCalled();
  });

  it('shows the project usage on the usage tab, keeping the general form hidden', async () => {
    render('/projects/p1/settings/usage');
    expect(screen.getByRole('tab', { name: 'Consumo' })).toHaveAttribute('aria-selected', 'true');
    expect(await screen.findByRole('region', { name: 'Runs' })).toBeInTheDocument();
    expect(api.getUsageSummary).toHaveBeenCalledWith(expect.objectContaining({ project_id: 'p1' }));
    expect(screen.getByRole('heading', { name: 'Configurações do projeto', hidden: true })).not.toBeVisible();
    await waitFor(() => expect(document.title).toBe('Propriedades · Alpha · Agentic Dev'));
  });

  it('keeps unsaved edits of the general tab when switching tabs', async () => {
    render('/projects/p1/settings');
    const name = screen.getByRole('textbox', { name: 'Nome' });
    await userEvent.clear(name);
    await userEvent.type(name, 'Renomeado');
    await userEvent.click(screen.getByRole('tab', { name: 'Consumo' }));
    expect(location()).toBe('/projects/p1/settings/usage');
    await screen.findByRole('region', { name: 'Runs' });
    await userEvent.click(screen.getByRole('tab', { name: 'Geral' }));
    expect(location()).toBe('/projects/p1/settings');
    expect(screen.getByRole('textbox', { name: 'Nome' })).toHaveValue('Renomeado');
  });

  it.each(['general', 'xyz'])('sends the /settings/%s address to the general tab', async (tab) => {
    render(`/projects/p1/settings/${tab}`);
    await waitFor(() => expect(location()).toBe('/projects/p1/settings'));
    expect(screen.getByRole('tab', { name: 'Geral' })).toHaveAttribute('aria-selected', 'true');
  });
});
