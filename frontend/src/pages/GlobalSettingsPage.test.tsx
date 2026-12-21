import { screen } from '@testing-library/react';
import { DEFAULT_HARNESSES } from '../components/settings/modelRules';
import { api } from '../services/api';
import { makeAppSettings, makeMe, makeProviderProfile } from '../test/factories';
import { renderWithProviders } from '../test/utils';
import { GlobalSettingsPage } from './GlobalSettingsPage';

function renderPage(permissions: string[]) {
  vi.spyOn(api, 'getMe').mockResolvedValue(makeMe({ permissions: permissions as never }));
  vi.spyOn(api, 'getSettings').mockResolvedValue(makeAppSettings());
  vi.spyOn(api, 'listHarnesses').mockResolvedValue(DEFAULT_HARNESSES);
  vi.spyOn(api, 'listModels').mockResolvedValue([]);
  return renderWithProviders(<GlobalSettingsPage />);
}

describe('GlobalSettingsPage provider profiles', () => {
  afterEach(() => vi.restoreAllMocks());

  it('announces the loading state while the settings load', () => {
    vi.spyOn(api, 'getMe').mockResolvedValue(makeMe());
    vi.spyOn(api, 'getSettings').mockReturnValue(new Promise(() => {}));
    vi.spyOn(api, 'listHarnesses').mockResolvedValue(DEFAULT_HARNESSES);
    renderWithProviders(<GlobalSettingsPage />);

    expect(screen.getByText('Carregando…')).toHaveAttribute('role', 'status');
  });

  it('shows the profiles section to an admin, with the token indicator and no token', async () => {
    const list = vi.spyOn(api, 'listProviderProfiles').mockResolvedValue([makeProviderProfile()]);
    renderPage(['settings.manage']);
    expect(await screen.findByRole('heading', { name: 'Perfis de provedor' })).toBeInTheDocument();
    expect(await screen.findByText('Token configurado')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Novo perfil' })).toBeInTheDocument();
    expect(list).toHaveBeenCalled();
  });

  it('does not show or load the section without settings.manage', async () => {
    const list = vi.spyOn(api, 'listProviderProfiles').mockResolvedValue([]);
    renderPage([]);
    await screen.findByRole('heading', { name: 'Configurações globais' });
    expect(screen.queryByRole('heading', { name: 'Perfis de provedor' })).not.toBeInTheDocument();
    expect(list).not.toHaveBeenCalled();
  });
});
