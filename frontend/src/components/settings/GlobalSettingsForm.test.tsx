import { QueryClient } from '@tanstack/react-query';
import { fireEvent, screen, waitFor, within } from '@testing-library/react';
import { AxiosError, type AxiosResponse } from 'axios';
import { queryKeys } from '../../hooks/useWebSocket';
import { api } from '../../services/api';
import { makeAppSettings, makeMe, makeModel } from '../../test/factories';
import { renderWithProviders, setupUser } from '../../test/utils';
import type { AppSettings, CatalogModel, Permission } from '../../types/api';
import { DEFAULT_HARNESSES } from './modelRules';
import { GlobalSettingsForm } from './GlobalSettingsForm';

const SAVED = makeAppSettings({ instance_name: 'Agentic Dev' });

function setup(
  permissions: Permission[] = ['settings.manage'],
  settings: AppSettings = SAVED,
  models: CatalogModel[] = [],
) {
  vi.spyOn(api, 'getMe').mockResolvedValue(makeMe({ permissions }));
  vi.spyOn(api, 'listHarnesses').mockResolvedValue(DEFAULT_HARNESSES);
  vi.spyOn(api, 'listModels').mockResolvedValue(models);
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  client.setQueryData(queryKeys.appSettings, settings);
  renderWithProviders(<GlobalSettingsForm settings={settings} />, client);
  return { client, user: setupUser() };
}

/** Waits for /me, after which an admin can edit. */
async function setupEditable(settings?: AppSettings, models?: CatalogModel[]) {
  const result = setup(['settings.manage'], settings, models);
  await screen.findByRole('button', { name: /Salvar/ });
  return result;
}

const nameInput = () => screen.getByRole('textbox', { name: 'Nome da instância' });
const toggle = (label: string) => screen.getByRole('switch', { name: label });
const saveButton = () => screen.getByRole('button', { name: /Salvar/ });
const discardButton = () => screen.getByRole('button', { name: 'Descartar alterações' });

function validationError(field: string, msg: string): AxiosError {
  return new AxiosError('Unprocessable', 'ERR_BAD_REQUEST', undefined, undefined, {
    status: 422,
    data: { detail: [{ loc: ['body', field], msg }] },
  } as AxiosResponse);
}

describe('GlobalSettingsForm', () => {
  afterEach(() => vi.restoreAllMocks());

  it('starts with the saved values and nothing to save', async () => {
    await setupEditable(makeAppSettings({ instance_name: 'Agentic Dev', new_project_auto_advance: { ...SAVED.new_project_auto_advance, review: true } }));
    expect(nameInput()).toHaveValue('Agentic Dev');
    expect(nameInput()).toHaveAccessibleDescription('Exibido na barra superior e no título das abas.');
    for (const label of ['Backlog', 'To Do', 'Doing', 'Staging']) expect(toggle(label)).not.toBeChecked();
    expect(toggle('Review')).toBeChecked();
    expect(screen.queryByRole('switch', { name: 'Production' })).not.toBeInTheDocument();
    expect(saveButton()).toBeDisabled();
    expect(discardButton()).toBeDisabled();
  });

  it('keeps the fields and the action footer inside the form', async () => {
    await setupEditable();

    const form = nameInput().closest('form');
    expect(form).not.toBeNull();
    expect(within(form!).getByRole('switch', { name: 'Backlog' })).toBeInTheDocument();
    expect(within(form!).getByRole('button', { name: /Salvar/ })).toBeInTheDocument();
    expect(within(form!).getByRole('button', { name: 'Restaurar padrões' })).toBeInTheDocument();
  });

  it('does not count spaces around the name as a change', async () => {
    const { user } = await setupEditable();
    await user.type(nameInput(), '  ');
    expect(saveButton()).toBeDisabled();
  });

  it('blocks an empty name with a message next to the field', async () => {
    const update = vi.spyOn(api, 'updateSettings');
    const { user } = await setupEditable();
    await user.clear(nameInput());
    await user.type(nameInput(), '   ');

    expect(nameInput()).toHaveAttribute('aria-invalid', 'true');
    expect(nameInput()).toHaveAccessibleDescription(/Informe o nome da instância\./);
    await user.click(saveButton());
    expect(update).not.toHaveBeenCalled();
  });

  it('blocks a name over 60 characters', async () => {
    const update = vi.spyOn(api, 'updateSettings');
    const { user } = await setupEditable();
    fireEvent.change(nameInput(), { target: { value: 'x'.repeat(61) } });

    expect(nameInput()).toHaveAttribute('aria-invalid', 'true');
    expect(nameInput()).toHaveAccessibleDescription(/Use no máximo 60 caracteres\./);
    await user.click(saveButton());
    expect(update).not.toHaveBeenCalled();
  });

  it('saves the trimmed name and every column, then updates the cache', async () => {
    const update = vi.spyOn(api, 'updateSettings').mockImplementation(async (body) => body);
    const { client, user } = await setupEditable();

    await user.clear(nameInput());
    await user.type(nameInput(), '  Meu Agentic  ');
    await user.click(toggle('To Do'));
    await user.click(toggle('Review'));
    await user.click(saveButton());

    const expected = {
      instance_name: 'Meu Agentic',
      new_project_auto_advance: { backlog: false, todo: true, doing: false, review: true, staging: false },
      structured_output_model_id: null,
    };
    expect(update).toHaveBeenCalledWith(expected);
    expect(await screen.findByRole('status')).toHaveTextContent('Alterações salvas');
    expect(client.getQueryData(queryKeys.appSettings)).toEqual(expected);
    expect(nameInput()).toHaveValue('Meu Agentic');
    expect(saveButton()).toBeDisabled();
  });

  it('saves once on a double click', async () => {
    let resolve: (value: AppSettings) => void = () => {};
    const update = vi.spyOn(api, 'updateSettings').mockReturnValue(new Promise((r) => (resolve = r)));
    const { user } = await setupEditable();

    await user.click(toggle('Doing'));
    await user.dblClick(saveButton());
    expect(update).toHaveBeenCalledTimes(1);
    expect(saveButton()).toBeDisabled();
    resolve(SAVED);
    expect(await screen.findByRole('status')).toHaveTextContent('Alterações salvas');
  });

  it('clears the previous message on a new edit', async () => {
    vi.spyOn(api, 'updateSettings').mockImplementation(async (body) => body);
    const { user } = await setupEditable();
    await user.click(toggle('Doing'));
    await user.click(saveButton());
    expect(await screen.findByRole('status')).toHaveTextContent('Alterações salvas');

    await user.click(toggle('Doing'));
    expect(screen.getByRole('status')).toBeEmptyDOMElement();
  });

  it('keeps the typed values and shows the error when saving fails', async () => {
    vi.spyOn(api, 'updateSettings').mockRejectedValue(new Error('Falha de rede'));
    const { user } = await setupEditable();

    await user.clear(nameInput());
    await user.type(nameInput(), 'Tentativa');
    await user.click(saveButton());

    expect(await screen.findByRole('alert')).toHaveTextContent('Falha de rede');
    expect(nameInput()).toHaveValue('Tentativa');
    expect(saveButton()).toBeEnabled();
  });

  it('shows a 422 next to the field it refers to', async () => {
    vi.spyOn(api, 'updateSettings').mockRejectedValue(validationError('instance_name', 'Nome inválido'));
    const { user } = await setupEditable();

    await user.clear(nameInput());
    await user.type(nameInput(), 'Nome');
    await user.click(saveButton());

    await waitFor(() => expect(nameInput()).toHaveAttribute('aria-invalid', 'true'));
    expect(nameInput()).toHaveAccessibleDescription(/Nome inválido/);
  });

  it('discards unsaved changes', async () => {
    const { user } = await setupEditable();
    await user.type(nameInput(), ' X');
    await user.click(toggle('Staging'));
    await user.click(discardButton());

    expect(nameInput()).toHaveValue('Agentic Dev');
    expect(toggle('Staging')).not.toBeChecked();
    expect(discardButton()).toBeDisabled();
  });

  describe('restore defaults', () => {
    const DEFAULTS = makeAppSettings();
    const CUSTOM = makeAppSettings({
      instance_name: 'Meu Agentic',
      new_project_auto_advance: { backlog: false, todo: true, doing: false, review: true, staging: false },
    });

    it('asks for confirmation, mentions clearing normalization model and does nothing on cancel', async () => {
      const reset = vi.spyOn(api, 'resetSettings');
      const { user } = await setupEditable(CUSTOM);
      await user.click(screen.getByRole('button', { name: 'Restaurar padrões' }));
      const dialog = screen.getByRole('dialog', { name: 'Restaurar padrões' });
      expect(dialog).toHaveTextContent('modelo padrão de normalização é limpo');
      await user.click(within(dialog).getByRole('button', { name: 'Cancelar' }));

      expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
      expect(reset).not.toHaveBeenCalled();
      expect(nameInput()).toHaveValue('Meu Agentic');
    });

    it('restores the defaults on confirm and updates the cache', async () => {
      const reset = vi.spyOn(api, 'resetSettings').mockResolvedValue(DEFAULTS);
      const { client, user } = await setupEditable(CUSTOM);
      await user.click(screen.getByRole('button', { name: 'Restaurar padrões' }));
      await user.click(within(screen.getByRole('dialog')).getByRole('button', { name: 'Confirmar' }));

      expect(reset).toHaveBeenCalledTimes(1);
      expect(await screen.findByRole('status')).toHaveTextContent('Padrões restaurados');
      expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
      expect(nameInput()).toHaveValue('Agentic Dev Control Plane');
      expect(toggle('To Do')).not.toBeChecked();
      expect(toggle('Review')).not.toBeChecked();
      expect(client.getQueryData(queryKeys.appSettings)).toEqual(DEFAULTS);
    });

    it('shows the error when restoring fails', async () => {
      vi.spyOn(api, 'resetSettings').mockRejectedValue(new Error('Falha de rede'));
      const { user } = await setupEditable(CUSTOM);
      await user.click(screen.getByRole('button', { name: 'Restaurar padrões' }));
      await user.click(within(screen.getByRole('dialog')).getByRole('button', { name: 'Confirmar' }));

      expect(await screen.findByRole('alert')).toHaveTextContent('Falha de rede');
      expect(nameInput()).toHaveValue('Meu Agentic');
    });
  });

  it('is read-only without settings.manage', async () => {
    const { user } = setup([]);
    expect(await screen.findByText('Somente administradores podem alterar as configurações globais.')).toBeInTheDocument();

    expect(nameInput()).toHaveAttribute('readonly');
    expect(nameInput()).toHaveAttribute('aria-readonly', 'true');
    await user.type(nameInput(), 'x');
    expect(nameInput()).toHaveValue('Agentic Dev');
    expect(toggle('Doing')).toBeDisabled();
    expect(screen.getByLabelText('Modelo padrão de normalização')).toBeDisabled();
    for (const name of [/Salvar/, 'Descartar alterações', 'Restaurar padrões', /Testar extração estruturada/]) {
      expect(screen.queryByRole('button', { name })).not.toBeInTheDocument();
    }
  });

  describe('Saídas estruturadas', () => {
    const MODELS = [
      makeModel({ id: 'm-no-profile', title: 'Local CLI', identifier: 'claude-local', provider_profile_id: null }),
      makeModel({
        id: 'm-agy',
        title: 'Gemini Agy',
        identifier: 'gemini-4-neon',
        harness: 'agy',
        provider_profile_id: 'pp-ignored',
      }),
      makeModel({
        id: 'm-flash',
        title: 'Gemini Flash',
        identifier: 'gemini-2.5-flash',
        harness: 'litellm',
        provider_profile_id: 'pp1',
        provider_profile_name: 'Gemini Cloud',
      }),
      makeModel({
        id: 'm-sonnet',
        title: 'Sonnet API',
        identifier: 'claude-sonnet-4-5',
        harness: 'claude',
        provider_profile_id: 'pp2',
        provider_profile_name: 'Anthropic',
      }),
    ];

    it('lists only models with structured output support and a provider profile, allowing testing before and after saving', async () => {
      const probe = vi.spyOn(api, 'testStructuredOutput').mockResolvedValue({
        ok: true,
        provider: 'gemini',
        model_identifier: 'gemini-2.5-flash',
        effective_mode: 'json',
        latency_ms: 350,
        input_tokens: 72,
        output_tokens: 14,
        error: null,
      });
      const update = vi.spyOn(api, 'updateSettings').mockImplementation(async (body) => ({
        ...SAVED,
        ...body,
        structured_output_model: { id: 'm-flash', title: 'Gemini Flash', identifier: 'gemini-2.5-flash' },
      }));

      const { user } = await setupEditable(SAVED, MODELS);
      const select = screen.getByLabelText('Modelo padrão de normalização') as HTMLSelectElement;
      await waitFor(() =>
        expect(Array.from(select.options).map((o) => o.text)).toEqual([
          'Sem modelo padrão (usar o modelo do próprio agente quando tiver perfil)',
          'Gemini Flash (gemini-2.5-flash)',
          'Sonnet API (claude-sonnet-4-5)',
        ]),
      );

      const testBtn = screen.getByRole('button', { name: /Testar extração estruturada/ });
      expect(testBtn).toBeDisabled();

      // Select before saving: button enables immediately and tests the selected model!
      await user.selectOptions(select, 'm-flash');
      expect(testBtn).toBeEnabled();
      expect(saveButton()).toBeEnabled();

      await user.click(testBtn);
      expect(probe).toHaveBeenCalledWith('m-flash');
      const probeResult = await screen.findByTestId('structured-output-test-result');
      expect(probeResult).toHaveTextContent('✔ Extração validada');
      expect(probeResult).toHaveTextContent('json');
      expect(probeResult).toHaveTextContent('72 / 14');
      expect(probeResult).toHaveTextContent('350 ms');

      // Save the selection
      await user.click(saveButton());
      expect(update).toHaveBeenCalledWith({
        instance_name: 'Agentic Dev',
        new_project_auto_advance: SAVED.new_project_auto_advance,
        structured_output_model_id: 'm-flash',
      });
      expect(await screen.findByText('Alterações salvas')).toBeInTheDocument();
      expect(saveButton()).toBeDisabled();

      // Still enabled after saving!
      expect(testBtn).toBeEnabled();
      await user.click(testBtn);
      expect(probe).toHaveBeenCalledTimes(2);
    });

    it('shows an alert when the structured output probe returns ok: false', async () => {
      vi.spyOn(api, 'testStructuredOutput').mockResolvedValue({
        ok: false,
        provider: 'gemini',
        model_identifier: 'gemini-2.5-flash',
        effective_mode: 'tools',
        latency_ms: 190,
        input_tokens: 0,
        output_tokens: 0,
        error: 'Timeout ao contatar provedor',
      });

      const savedWithModel = makeAppSettings({
        instance_name: 'Agentic Dev',
        structured_output_model_id: 'm-flash',
        structured_output_model: { id: 'm-flash', title: 'Gemini Flash', identifier: 'gemini-2.5-flash' },
      });
      const { user } = await setupEditable(savedWithModel, MODELS);
      await user.click(screen.getByRole('button', { name: /Testar extração estruturada/ }));

      const alert = await screen.findByRole('alert');
      expect(alert).toHaveTextContent('✖ Timeout ao contatar provedor');
      expect(alert).toHaveTextContent('190 ms');
    });
  });
});
