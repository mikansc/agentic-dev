import { screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { AxiosError, AxiosHeaders } from 'axios';
import { api } from '../../services/api';
import { makeProviderProfile, renderWithProviders } from '../../test/utils';
import type { ProviderProfile } from '../../types/api';
import { ProviderProfileFormDialog } from './ProviderProfileFormDialog';

function renderDialog(profile: ProviderProfile | null = null) {
  const onClose = vi.fn();
  return { onClose, ...renderWithProviders(<ProviderProfileFormDialog profile={profile} onClose={onClose} />) };
}

const field = (name: string) => screen.getByLabelText(name) as HTMLInputElement;

describe('ProviderProfileFormDialog', () => {
  afterEach(() => vi.restoreAllMocks());

  it('creates a profile with name, URL and token, and refreshes the list', async () => {
    const create = vi.spyOn(api, 'createProviderProfile').mockResolvedValue(makeProviderProfile());
    const { client, onClose } = renderDialog();
    const invalidate = vi.spyOn(client, 'invalidateQueries');
    await userEvent.type(field('Nome'), 'GLM');
    await userEvent.type(field('URL'), 'https://api.z.ai/api/anthropic');
    await userEvent.type(field('Token'), 'sk-secret');
    await userEvent.click(screen.getByRole('button', { name: 'Salvar' }));
    expect(create).toHaveBeenCalledWith({ name: 'GLM', base_url: 'https://api.z.ai/api/anthropic', token: 'sk-secret' });
    await waitFor(() => expect(onClose).toHaveBeenCalled());
    expect(invalidate).toHaveBeenCalledWith({ queryKey: ['providerProfiles'] });
  });

  it('refuses an invalid URL and a missing token without calling the API', async () => {
    const create = vi.spyOn(api, 'createProviderProfile');
    renderDialog();
    await userEvent.type(field('Nome'), 'GLM');
    await userEvent.type(field('URL'), 'api.z.ai');
    await userEvent.click(screen.getByRole('button', { name: 'Salvar' }));
    expect(screen.getByText('Comece com http:// ou https://.')).toBeInTheDocument();
    expect(screen.getByText('Informe o token.')).toBeInTheDocument();
    expect(field('URL')).toHaveAttribute('aria-invalid', 'true');
    expect(create).not.toHaveBeenCalled();
  });

  it('refuses a URL with credentials', async () => {
    renderDialog();
    await userEvent.type(field('URL'), 'https://user:pw@a.io');
    await userEvent.click(screen.getByRole('button', { name: 'Salvar' }));
    expect(screen.getByText('Não inclua credenciais na URL.')).toBeInTheDocument();
  });

  it('shows an always enabled, empty token field with the help text and autocomplete off', () => {
    renderDialog(makeProviderProfile());
    const token = field('Token');
    expect(token).toBeEnabled();
    expect(token).toHaveValue('');
    expect(token).toHaveAttribute('type', 'password');
    expect(token).toHaveAttribute('autocomplete', 'new-password');
    expect(screen.getByText('deixe em branco para manter o atual')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Salvar' })).toBeDisabled();
    expect(screen.queryByRole('checkbox')).not.toBeInTheDocument();
  });

  it('edits name and URL without sending a token', async () => {
    const update = vi.spyOn(api, 'updateProviderProfile').mockResolvedValue(makeProviderProfile());
    const { onClose } = renderDialog(makeProviderProfile());
    await userEvent.clear(field('Nome'));
    await userEvent.type(field('Nome'), 'GLM 2');
    await userEvent.clear(field('URL'));
    await userEvent.type(field('URL'), 'https://b.io');
    await userEvent.click(screen.getByRole('button', { name: 'Salvar' }));
    expect(update).toHaveBeenCalledTimes(1);
    expect(update).toHaveBeenCalledWith('pp1', { name: 'GLM 2', base_url: 'https://b.io' });
    expect(update.mock.calls[0]?.[1]).not.toHaveProperty('token');
    await waitFor(() => expect(onClose).toHaveBeenCalled());
  });

  it('sends the new token once the field is filled', async () => {
    const update = vi.spyOn(api, 'updateProviderProfile').mockResolvedValue(makeProviderProfile());
    renderDialog(makeProviderProfile());
    await userEvent.type(field('Token'), 'sk-new');
    await userEvent.click(screen.getByRole('button', { name: 'Salvar' }));
    expect(update).toHaveBeenCalledWith('pp1', { token: 'sk-new' });
  });

  it('shows a duplicated name on the name field', async () => {
    const headers = new AxiosHeaders();
    vi.spyOn(api, 'updateProviderProfile').mockRejectedValue(
      new AxiosError('x', 'ERR_BAD_REQUEST', undefined, undefined, {
        status: 409,
        statusText: '',
        data: { detail: 'Provider profile name already in use' },
        headers,
        config: { headers },
      }),
    );
    renderDialog(makeProviderProfile());
    await userEvent.clear(field('Nome'));
    await userEvent.type(field('Nome'), 'Outro');
    await userEvent.click(screen.getByRole('button', { name: 'Salvar' }));
    expect(await screen.findByText('Já existe um perfil com este nome.')).toBeInTheDocument();
  });
});
