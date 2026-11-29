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

const field = (name: string | RegExp) => screen.getByLabelText(name) as HTMLInputElement;

describe('ProviderProfileFormDialog', () => {
  afterEach(() => vi.restoreAllMocks());

  it('defaults to Anthropic with optional URL and creates a profile with custom URL', async () => {
    const create = vi.spyOn(api, 'createProviderProfile').mockResolvedValue(makeProviderProfile());
    const { client, onClose } = renderDialog();
    const invalidate = vi.spyOn(client, 'invalidateQueries');

    const providerSelect = screen.getByLabelText('Provedor') as HTMLSelectElement;
    expect(providerSelect.value).toBe('anthropic');
    expect(Array.from(providerSelect.options).map((o) => o.text)).toEqual([
      'Anthropic',
      'OpenAI',
      'Gemini',
      'DeepSeek',
      'OpenRouter',
      'Ollama',
      'OpenAI Compatível (Custom)',
    ]);

    await userEvent.type(field('Nome'), 'GLM');
    await userEvent.type(field('URL base (opcional)'), 'https://api.z.ai/api/anthropic');
    await userEvent.type(field('Token'), 'sk-secret');
    await userEvent.click(screen.getByRole('button', { name: 'Salvar' }));
    expect(create).toHaveBeenCalledWith({
      name: 'GLM',
      provider: 'anthropic',
      base_url: 'https://api.z.ai/api/anthropic',
      token: 'sk-secret',
    });
    await waitFor(() => expect(onClose).toHaveBeenCalled());
    expect(invalidate).toHaveBeenCalledWith({ queryKey: ['providerProfiles'] });
  });

  it('creates a cloud profile with empty URL using the official default endpoint (base_url: null)', async () => {
    const create = vi.spyOn(api, 'createProviderProfile').mockResolvedValue(
      makeProviderProfile({ name: 'Gemini Cloud', provider: 'gemini', base_url: null }),
    );
    const { onClose } = renderDialog();
    await userEvent.type(field('Nome'), 'Gemini Cloud');
    await userEvent.selectOptions(screen.getByLabelText('Provedor'), 'gemini');
    expect(screen.getByText(/endereço oficial do provedor/i)).toBeInTheDocument();
    await userEvent.type(field('Token'), 'AIza-secret');
    await userEvent.click(screen.getByRole('button', { name: 'Salvar' }));
    expect(create).toHaveBeenCalledWith({
      name: 'Gemini Cloud',
      provider: 'gemini',
      base_url: null,
      token: 'AIza-secret',
    });
    await waitFor(() => expect(onClose).toHaveBeenCalled());
  });

  it('requires URL base with localhost placeholder for Ollama and refuses blank URL', async () => {
    const create = vi.spyOn(api, 'createProviderProfile');
    renderDialog();
    await userEvent.type(field('Nome'), 'Local Ollama');
    await userEvent.selectOptions(screen.getByLabelText('Provedor'), 'ollama');
    const urlInput = field('URL base');
    expect(urlInput).toHaveAttribute('placeholder', 'http://localhost:11434');
    await userEvent.type(field('Token'), 'ollama');
    await userEvent.click(screen.getByRole('button', { name: 'Salvar' }));
    expect(screen.getByText('Informe a URL base.')).toBeInTheDocument();
    expect(urlInput).toHaveAttribute('aria-invalid', 'true');
    expect(create).not.toHaveBeenCalled();
  });

  it('refuses an invalid URL and a missing token without calling the API', async () => {
    const create = vi.spyOn(api, 'createProviderProfile');
    renderDialog();
    await userEvent.type(field('Nome'), 'GLM');
    await userEvent.type(field(/^URL base/), 'api.z.ai');
    await userEvent.click(screen.getByRole('button', { name: 'Salvar' }));
    expect(screen.getByText('Comece com http:// ou https://.')).toBeInTheDocument();
    expect(screen.getByText('Informe o token.')).toBeInTheDocument();
    expect(field(/^URL base/)).toHaveAttribute('aria-invalid', 'true');
    expect(create).not.toHaveBeenCalled();
  });

  it('refuses a URL with credentials', async () => {
    renderDialog();
    await userEvent.type(field(/^URL base/), 'https://user:pw@a.io');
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
    await userEvent.clear(field(/^URL base/));
    await userEvent.type(field(/^URL base/), 'https://b.io');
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

  it('shows an alert listing linked Claude models when changing provider away from Anthropic fails with 409', async () => {
    const headers = new AxiosHeaders();
    vi.spyOn(api, 'updateProviderProfile').mockRejectedValue(
      new AxiosError('x', 'ERR_BAD_REQUEST', undefined, undefined, {
        status: 409,
        statusText: '',
        data: {
          code: 'provider_profile_claude_models',
          detail: 'Provider profile has claude models',
          models: [{ id: 'm1', title: 'Sonnet', identifier: 'claude-sonnet-5' }],
        },
        headers,
        config: { headers },
      }),
    );
    renderDialog(makeProviderProfile({ provider: 'anthropic', base_url: null }));
    await userEvent.selectOptions(screen.getByLabelText('Provedor'), 'openai');
    await userEvent.click(screen.getByRole('button', { name: 'Salvar' }));
    const alert = await screen.findByRole('alert');
    expect(alert).toHaveTextContent('Sonnet (claude-sonnet-5)');
    expect(alert).toHaveTextContent('Anthropic');
  });
});
