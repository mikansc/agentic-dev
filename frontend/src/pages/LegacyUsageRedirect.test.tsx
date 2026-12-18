import { screen, waitFor } from '@testing-library/react';
import { api } from '../services/api';
import { touchRecent } from '../services/preferences';
import { makeMe, makeProject } from '../test/factories';
import { renderWithProviders } from '../test/utils';
import { LegacyUsageRedirect } from './LegacyUsageRedirect';

const render = (route: string) => renderWithProviders(<LegacyUsageRedirect />, { route, path: '/usage' });
const destination = () => {
  const probe = screen.getByTestId('location');
  return `${probe.textContent}${probe.getAttribute('data-search')}`;
};

describe('LegacyUsageRedirect', () => {
  beforeEach(() => {
    localStorage.clear();
    vi.spyOn(api, 'getMe').mockResolvedValue(makeMe());
    vi.spyOn(api, 'listProjects').mockResolvedValue([
      makeProject({ id: 'p1', name: 'Alpha' }),
      makeProject({ id: 'p2', name: 'Beta' }),
    ]);
  });
  afterEach(() => vi.restoreAllMocks());

  it('opens the usage tab of the linked project, keeping every filter but the project', async () => {
    render('/usage?project=p2&period=7d&agent=x&source=card&status=failed');
    await waitFor(() =>
      expect(destination()).toBe('/projects/p2/settings/usage?period=7d&agent=x&source=card&status=failed'),
    );
  });

  it('keeps a custom range', async () => {
    render('/usage?project=p1&period=custom&from=2026-10-01&to=2026-10-15');
    await waitFor(() => expect(destination()).toBe('/projects/p1/settings/usage?period=custom&from=2026-10-01&to=2026-10-15'));
  });

  it('falls back to the most recent project without a linked one', async () => {
    touchRecent('alice', 'p1');
    render('/usage');
    await waitFor(() => expect(destination()).toBe('/projects/p1/settings/usage'));
  });

  it('drops the agent when the linked project no longer exists', async () => {
    touchRecent('alice', 'p1');
    render('/usage?project=gone&agent=x&period=month');
    await waitFor(() => expect(destination()).toBe('/projects/p1/settings/usage?period=month'));
  });

  it('goes home without a linked or recent project', async () => {
    render('/usage?period=7d');
    await waitFor(() => expect(destination()).toBe('/'));
  });

  it('goes home without projects', async () => {
    vi.mocked(api.listProjects).mockResolvedValue([]);
    render('/usage?project=p1');
    await waitFor(() => expect(destination()).toBe('/'));
  });

  it('goes home when the projects cannot be loaded', async () => {
    vi.mocked(api.listProjects).mockRejectedValue(new Error('boom'));
    render('/usage?project=p1');
    await waitFor(() => expect(destination()).toBe('/'));
  });

  it('says it is loading meanwhile', () => {
    vi.mocked(api.listProjects).mockReturnValue(new Promise(() => {}));
    render('/usage');
    expect(screen.getByText('Carregando…')).toBeInTheDocument();
  });
});
