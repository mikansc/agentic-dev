import { act, fireEvent, screen } from '@testing-library/react';
import { AxiosError, AxiosHeaders } from 'axios';
import { makeRepoTemplate, renderWithProviders, setupUser } from '../../test/utils';
import { draftToDefinition } from './templateDraft';
import { TemplateEditor } from './TemplateEditor';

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

function renderEditor(props: Partial<Parameters<typeof TemplateEditor>[0]> = {}) {
  const onSave = vi.fn();
  const onCancel = vi.fn();
  const view = renderWithProviders(
    <TemplateEditor onSave={onSave} onCancel={onCancel} {...props} />,
  );
  return { onSave, onCancel, ...view };
}

describe('TemplateEditor (formulário visual)', () => {
  it('builds parameters, files and project defaults from the assisted form', async () => {
    const { onSave } = renderEditor();

    await user.type(screen.getByLabelText('Nome do template *'), 'serviço HTTP');
    await user.type(screen.getByLabelText('Descrição do template'), 'Serviço com Docker e CI.');

    await user.click(screen.getByRole('button', { name: 'Adicionar parâmetro' }));
    await user.type(screen.getByLabelText('Nome do parâmetro *'), 'service');
    await user.selectOptions(screen.getByLabelText('Tipo do parâmetro'), 'select');
    fireEvent.change(screen.getByLabelText('Opções (uma por linha)'), {
      target: { value: 'node\npython' },
    });
    await user.selectOptions(screen.getByLabelText('Valor padrão'), 'python');
    await user.click(screen.getByRole('checkbox', { name: 'Obrigatório' }));

    await user.click(screen.getByRole('button', { name: 'Adicionar arquivo' }));
    await user.type(screen.getByLabelText('Caminho do arquivo *'), 'README.md');
    fireEvent.change(screen.getByLabelText('Conteúdo do arquivo'), {
      target: { value: '# {{project_name}}' },
    });

    await user.click(screen.getByRole('button', { name: 'Salvar template' }));

    expect(onSave).toHaveBeenCalledTimes(1);
    expect(draftToDefinition(onSave.mock.calls[0]![0])).toEqual({
      parameters: [
        {
          name: 'service',
          type: 'select',
          label: null,
          description: null,
          required: true,
          default: 'python',
          options: ['node', 'python'],
        },
      ],
      files: { 'README.md': '# {{project_name}}' },
      project_defaults: { default_branch: 'main', worktree_setup_command: null, adr_dir: 'docs/adr' },
    });
  });

  it('keeps a boolean parameter without default as null in the payload', async () => {
    const { onSave } = renderEditor();

    await user.type(screen.getByLabelText('Nome do template *'), 'com flag');
    await user.click(screen.getByRole('button', { name: 'Adicionar parâmetro' }));
    await user.type(screen.getByLabelText('Nome do parâmetro *'), 'flag');
    await user.selectOptions(screen.getByLabelText('Tipo do parâmetro'), 'boolean');

    expect(screen.getByLabelText('Valor padrão')).toHaveValue('');
    await user.click(screen.getByRole('button', { name: 'Salvar template' }));

    expect(draftToDefinition(onSave.mock.calls[0]![0]).parameters[0]).toMatchObject({
      name: 'flag',
      type: 'boolean',
      default: null,
    });
  });

  it('does not lose parameter rows added in the same batch', () => {
    renderEditor();

    const add = screen.getByRole('button', { name: 'Adicionar parâmetro' });
    act(() => {
      add.click();
      add.click();
    });

    expect(screen.getAllByLabelText('Nome do parâmetro *')).toHaveLength(2);
  });

  it('keeps the built-in name read-only and explains the protection', () => {
    renderEditor({ template: makeRepoTemplate() });

    expect(screen.getByLabelText('Nome do template *')).toBeDisabled();
    expect(screen.getByLabelText('Nome do template *')).toHaveValue('em branco');
    expect(screen.getByText(/o nome não pode ser alterado e a exclusão fica desabilitada/i)).toBeInTheDocument();
    expect(screen.getByLabelText('Descrição do template')).toBeEnabled();
  });

  it('renders backend errors mapped to the form root', () => {
    renderEditor({
      error: apiError(422, {
        detail: [{ loc: ['body', 'unexpected'], msg: 'Value error, unexpected field refused' }],
      }),
    });

    expect(screen.getByText('unexpected field refused')).toBeInTheDocument();
  });

  it('clears the backend error on the first field edit', async () => {
    renderEditor({
      error: apiError(422, {
        detail: [{ loc: ['body', 'description'], msg: 'Value error, description refused' }],
      }),
    });

    expect(screen.getByText('description refused')).toBeInTheDocument();
    await user.type(screen.getByLabelText('Descrição do template'), 'ajustada');

    expect(screen.queryByText('description refused')).not.toBeInTheDocument();
  });

  it('blocks saving locally when required fields are missing', async () => {
    const { onSave } = renderEditor();

    await user.click(screen.getByRole('button', { name: 'Salvar template' }));

    expect(screen.getByText('Informe o nome do template.')).toBeInTheDocument();
    expect(onSave).not.toHaveBeenCalled();
  });

  it('shows backend 422 errors on the matching section and preserves the typed content', () => {
    const template = makeRepoTemplate({
      is_builtin: false,
      description: 'Serviço existente',
      definition: {
        parameters: [
          {
            name: 'service',
            type: 'string',
            label: null,
            description: null,
            required: true,
            default: null,
            options: null,
          },
        ],
        files: {},
        project_defaults: { default_branch: 'main', worktree_setup_command: null, adr_dir: 'docs/adr' },
      },
    });
    renderEditor({
      template,
      error: apiError(422, {
        detail: [
          { loc: ['body', 'definition', 'files'], msg: 'Value error, file path must use relative paths' },
          {
            loc: ['body', 'definition', 'parameters', 0, 'name'],
            msg: "Value error, parameter name 'repo_name' collides with built-in variable",
          },
        ],
      }),
    });

    expect(screen.getByText('file path must use relative paths')).toBeInTheDocument();
    expect(screen.getByText("parameter name 'repo_name' collides with built-in variable")).toBeInTheDocument();
    expect(screen.getByLabelText('Descrição do template')).toHaveValue('Serviço existente');
    expect(screen.getByLabelText('Nome do parâmetro *')).toHaveValue('service');
  });
});

describe('TemplateEditor (aba JSON)', () => {
  const payload = {
    name: 'api template',
    description: 'Template descrito no JSON.',
    definition: {
      parameters: [],
      files: { 'README.md': '# {{project_name}}' },
      project_defaults: { default_branch: 'main', worktree_setup_command: null, adr_dir: 'docs/adr' },
    },
  };

  it('keeps the assisted form and the JSON tab synchronized in both directions', async () => {
    renderEditor();

    await user.type(screen.getByLabelText('Nome do template *'), 'serviço HTTP');
    await user.click(screen.getByRole('tab', { name: 'JSON' }));

    const json = screen.getByLabelText('JSON do template') as HTMLTextAreaElement;
    expect(json.value).toContain('"name": "serviço HTTP"');

    fireEvent.change(json, { target: { value: JSON.stringify(payload, null, 2) } });
    expect(screen.queryByText(/JSON inválido/)).not.toBeInTheDocument();

    await user.click(screen.getByRole('tab', { name: 'Formulário' }));

    expect(screen.getByLabelText('Nome do template *')).toHaveValue('api template');
    expect(screen.getByLabelText('Descrição do template')).toHaveValue('Template descrito no JSON.');
    expect(screen.getByLabelText('Caminho do arquivo *')).toHaveValue('README.md');
  });

  it('blocks the return to the assisted form while the JSON is invalid', async () => {
    renderEditor();

    await user.click(screen.getByRole('tab', { name: 'JSON' }));
    const json = screen.getByLabelText('JSON do template');
    fireEvent.change(json, { target: { value: '{ "name": ' } });

    expect(screen.getByText(/JSON inválido/)).toBeInTheDocument();
    await user.click(screen.getByRole('tab', { name: 'Formulário' }));

    expect(screen.getByRole('tab', { name: 'JSON' })).toHaveAttribute('aria-selected', 'true');
    expect(screen.getByText(/JSON inválido/)).toBeInTheDocument();
  });

  it('saves the template from the JSON tab', async () => {
    const { onSave } = renderEditor();

    await user.click(screen.getByRole('tab', { name: 'JSON' }));
    fireEvent.change(screen.getByLabelText('JSON do template'), {
      target: { value: JSON.stringify(payload, null, 2) },
    });
    await user.click(screen.getByRole('button', { name: 'Salvar template' }));

    expect(onSave).toHaveBeenCalledTimes(1);
    expect(onSave.mock.calls[0]![0].name).toBe('api template');
    expect(draftToDefinition(onSave.mock.calls[0]![0])).toEqual(payload.definition);
  });

  it('refuses to rename the built-in template from the JSON tab', async () => {
    const { onSave } = renderEditor({ template: makeRepoTemplate() });

    await user.click(screen.getByRole('tab', { name: 'JSON' }));
    fireEvent.change(screen.getByLabelText('JSON do template'), {
      target: {
        value: JSON.stringify({ ...payload, name: 'outro nome', definition: makeRepoTemplate().definition }, null, 2),
      },
    });
    await user.click(screen.getByRole('button', { name: 'Salvar template' }));

    expect(screen.getByRole('tab', { name: 'JSON' })).toHaveAttribute('aria-selected', 'true');
    expect(screen.getByText('O nome do template embutido não pode ser alterado.')).toBeInTheDocument();
    expect(onSave).not.toHaveBeenCalled();
  });

  it('blocks the return to the form when the JSON renames the built-in', async () => {
    renderEditor({ template: makeRepoTemplate() });

    await user.click(screen.getByRole('tab', { name: 'JSON' }));
    fireEvent.change(screen.getByLabelText('JSON do template'), {
      target: { value: JSON.stringify({ ...payload, name: 'outro nome' }, null, 2) },
    });
    await user.click(screen.getByRole('tab', { name: 'Formulário' }));

    expect(screen.getByRole('tab', { name: 'JSON' })).toHaveAttribute('aria-selected', 'true');
    expect(screen.getByText('O nome do template embutido não pode ser alterado.')).toBeInTheDocument();
  });
});
