import { screen, waitFor, within } from '@testing-library/react';
import { AxiosError, AxiosHeaders } from 'axios';
import { api } from '../../services/api';
import { makeRepoTemplate } from '../../test/factories';
import { renderWithProviders, setupUser } from '../../test/utils';
import type { RepoTemplate } from '../../types/api';
import { TemplateManage } from './TemplateManage';

let user: ReturnType<typeof setupUser>;

beforeEach(() => {
  user = setupUser();
});

afterEach(() => vi.restoreAllMocks());

const CUSTOM: RepoTemplate = makeRepoTemplate({
  id: 't-service',
  name: 'serviço HTTP',
  description: 'Serviço com Docker e CI.',
  is_builtin: false,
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

function renderManage(templates: RepoTemplate[]) {
  return renderWithProviders(<TemplateManage templates={templates} />);
}

function itemOf(name: string): HTMLElement {
  return screen.getByText(name).closest('li') as HTMLElement;
}

describe('TemplateManage', () => {
  it('lists the catalog with the built-in marker and blocks deleting the built-in', () => {
    renderManage([makeRepoTemplate(), CUSTOM]);

    expect(screen.getByText('em branco')).toBeInTheDocument();
    expect(screen.getByText('Embutido')).toBeInTheDocument();
    expect(screen.getByText('Serviço com Docker e CI.')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Excluir em branco' })).toBeDisabled();
    expect(screen.getByRole('button', { name: 'Excluir serviço HTTP' })).toBeEnabled();
    expect(screen.getByText(/o nome e a exclusão são bloqueados/i)).toBeInTheDocument();
  });

  it('creates a template and returns to the refreshed list', async () => {
    const create = vi
      .spyOn(api, 'createRepoTemplate')
      .mockResolvedValue(makeRepoTemplate({ id: 't-new', name: 'novo', is_builtin: false }));
    renderManage([makeRepoTemplate()]);

    await user.click(screen.getByRole('button', { name: 'Novo template' }));
    await user.type(screen.getByLabelText('Nome do template *'), 'novo');
    await user.click(screen.getByRole('button', { name: 'Salvar template' }));

    await waitFor(() => expect(create).toHaveBeenCalledTimes(1));
    expect(create).toHaveBeenCalledWith({
      name: 'novo',
      description: null,
      definition: {
        parameters: [],
        files: {},
        project_defaults: { default_branch: 'main', worktree_setup_command: null, adr_dir: 'docs/adr' },
      },
    });
    expect(await screen.findByText('Templates cadastrados')).toBeInTheDocument();
  });

  it('updates the built-in without sending its protected name', async () => {
    const update = vi.spyOn(api, 'updateRepoTemplate').mockResolvedValue(makeRepoTemplate());
    renderManage([makeRepoTemplate()]);

    await user.click(within(itemOf('em branco')).getByRole('button', { name: 'Editar' }));
    const description = screen.getByLabelText('Descrição do template');
    await user.clear(description);
    await user.type(description, 'Nova descrição');
    await user.click(screen.getByRole('button', { name: 'Salvar template' }));

    await waitFor(() => expect(update).toHaveBeenCalledTimes(1));
    const [id, body] = update.mock.calls[0]!;
    expect(id).toBe('t-blank');
    expect(body).not.toHaveProperty('name');
    expect(body.description).toBe('Nova descrição');
    expect(body.definition?.project_defaults.default_branch).toBe('main');
  });

  it('deletes a custom template after confirmation', async () => {
    const remove = vi.spyOn(api, 'deleteRepoTemplate').mockResolvedValue(undefined);
    renderManage([makeRepoTemplate(), CUSTOM]);

    await user.click(screen.getByRole('button', { name: 'Excluir serviço HTTP' }));
    const dialog = await screen.findByRole('dialog', { name: 'Excluir template' });
    await user.click(within(dialog).getByRole('button', { name: 'Excluir' }));

    await waitFor(() => expect(remove).toHaveBeenCalledWith('t-service'));
    expect(await screen.findByText('Template excluído.')).toBeInTheDocument();
    expect(screen.queryByRole('dialog', { name: 'Excluir template' })).not.toBeInTheDocument();
  });

  it('keeps the dialog open with the protection message when the API answers 409', async () => {
    vi.spyOn(api, 'deleteRepoTemplate').mockRejectedValue(
      apiError(409, { code: 'template_protected', detail: 'Built-in templates cannot be deleted.' }),
    );
    renderManage([CUSTOM]);

    await user.click(screen.getByRole('button', { name: 'Excluir serviço HTTP' }));
    const dialog = await screen.findByRole('dialog', { name: 'Excluir template' });
    await user.click(within(dialog).getByRole('button', { name: 'Excluir' }));

    expect(
      await screen.findByText('Template embutido protegido: ele não pode ser excluído.'),
    ).toBeInTheDocument();
    expect(within(dialog).getByRole('button', { name: 'Excluir' })).toBeEnabled();
  });

  it('shows a backend 422 error on the editor without losing the typed content', async () => {
    vi.spyOn(api, 'createRepoTemplate').mockRejectedValue(
      apiError(422, {
        detail: [{ loc: ['body', 'definition', 'files'], msg: 'Value error, file paths must be relative' }],
      }),
    );
    renderManage([makeRepoTemplate()]);

    await user.click(screen.getByRole('button', { name: 'Novo template' }));
    await user.type(screen.getByLabelText('Nome do template *'), 'novo');
    await user.click(screen.getByRole('button', { name: 'Salvar template' }));

    expect(await screen.findByText('file paths must be relative')).toBeInTheDocument();
    expect(screen.getByLabelText('Nome do template *')).toHaveValue('novo');
    expect(screen.getByRole('button', { name: 'Salvar template' })).toBeEnabled();
  });
});
