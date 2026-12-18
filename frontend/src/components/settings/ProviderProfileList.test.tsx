import { screen, waitFor, within } from '@testing-library/react';
import { AxiosError, AxiosHeaders } from 'axios';
import { api } from '../../services/api';
import { makeProviderProfile } from '../../test/factories';
import { renderWithProviders, setupUser } from '../../test/utils';
import { ProviderProfileList } from './ProviderProfileList';

let user: ReturnType<typeof setupUser>;

beforeEach(() => {
  user = setupUser();
});

function apiError(status: number, body: object): AxiosError {
  const headers = new AxiosHeaders();
  return new AxiosError('Request failed', 'ERR_BAD_REQUEST', undefined, undefined, {
    status,
    statusText: '',
    data: body,
    headers,
    config: { headers },
  });
}

describe('ProviderProfileList', () => {
  afterEach(() => vi.restoreAllMocks());

  it('lists name, provider label, URL (or Padrão oficial when null) and the token indicator, never a token', () => {
    renderWithProviders(
      <ProviderProfileList
        profiles={[
          makeProviderProfile(),
          makeProviderProfile({
            id: 'pp2',
            name: 'Gemini Cloud',
            provider: 'gemini',
            base_url: null,
            token_configured: false,
          }),
        ]}
      />,
    );
    const headers = screen.getAllByRole('columnheader').map((th) => th.textContent);
    expect(headers.slice(0, 4)).toEqual(['Nome', 'Provedor', 'URL', 'Token']);

    const rows = screen.getAllByRole('row').slice(1);
    expect(rows.map((row) => within(row).getAllByRole('cell').slice(0, 4).map((c) => c.textContent))).toEqual([
      ['GLM', 'Anthropic', 'https://api.z.ai/api/anthropic', 'Token configurado'],
      ['Gemini Cloud', 'Gemini', 'Padrão oficial', 'Sem token'],
    ]);
  });

  it('says so when there is no profile', () => {
    renderWithProviders(<ProviderProfileList profiles={[]} />);
    expect(screen.getByText('Nenhum perfil de provedor cadastrado.')).toBeInTheDocument();
  });

  it('deletes a profile and refreshes the list', async () => {
    const remove = vi.spyOn(api, 'deleteProviderProfile').mockResolvedValue(undefined);
    const { client } = renderWithProviders(<ProviderProfileList profiles={[makeProviderProfile()]} />);
    const invalidate = vi.spyOn(client, 'invalidateQueries');
    await user.click(screen.getByRole('button', { name: 'Excluir GLM' }));
    const dialog = await screen.findByRole('dialog');
    await user.type(within(dialog).getByLabelText('Digite o nome do perfil para confirmar'), 'GLM');
    await user.click(within(dialog).getByRole('button', { name: 'Excluir' }));
    expect(remove).toHaveBeenCalledWith('pp1');
    await waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument());
    expect(invalidate).toHaveBeenCalledWith({ queryKey: ['providerProfiles'] });
  });

  it('lists the models of a 409 and keeps the profile', async () => {
    vi.spyOn(api, 'deleteProviderProfile').mockRejectedValue(
      apiError(409, {
        code: 'provider_profile_in_use',
        models: [
          { id: 'm1', title: 'GLM 4.6', identifier: 'glm-4.6' },
          { id: 'm2', title: 'GLM Air', identifier: 'glm-air' },
        ],
      }),
    );
    renderWithProviders(<ProviderProfileList profiles={[makeProviderProfile()]} />);
    await user.click(screen.getByRole('button', { name: 'Excluir GLM' }));
    const dialog = await screen.findByRole('dialog');
    await user.type(within(dialog).getByLabelText('Digite o nome do perfil para confirmar'), 'GLM');
    await user.click(within(dialog).getByRole('button', { name: 'Excluir' }));

    const models = await within(dialog).findByRole('list', { name: 'Modelos que usam o perfil' });
    expect(within(models).getAllByRole('listitem').map((li) => li.textContent)).toEqual(['GLM 4.6 (glm-4.6)', 'GLM Air (glm-air)']);
    expect(within(dialog).getByRole('status')).toHaveTextContent('Este perfil é usado por modelos do catálogo');
    expect(within(dialog).getByRole('button', { name: 'Excluir' })).toBeDisabled();
    expect(within(dialog).queryByRole('textbox')).not.toBeInTheDocument();
    await user.click(within(dialog).getByRole('button', { name: 'Cancelar' }));
    expect(screen.getByText('https://api.z.ai/api/anthropic')).toBeInTheDocument();
  });
});
