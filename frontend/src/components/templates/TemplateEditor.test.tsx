import { useState } from 'react';
import { act, fireEvent, screen } from '@testing-library/react';
import { AxiosError, AxiosHeaders } from 'axios';
import { makeRepoTemplate } from '../../test/factories';
import type { RepoTemplate } from '../../types/api';
import { renderWithProviders, setupUser } from '../../test/utils';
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

/** Swaps the edited template for a refreshed object with the same id. */
function EditorHarness({ initial, updated }: { initial: RepoTemplate; updated: RepoTemplate }) {
  const [template, setTemplate] = useState(initial);
  return (
    <>
      <button type="button" onClick={() => setTemplate(updated)}>
        Atualizar template
      </button>
      <TemplateEditor template={template} onSave={() => {}} onCancel={() => {}} />
    </>
  );
}

describe('TemplateEditor (formulário visual)', () => {
  it('resets the draft when the template object changes under the same id', async () => {
    const initial = makeRepoTemplate({
      id: 't-refresh',
      is_builtin: false,
      name: 'Original',
      definition: {
        parameters: [
          {
            name: 'service',
            type: 'string',
            label: null,
            description: null,
            required: true,
            default: 'api',
            options: null,
          },
        ],
        files: {},
        project_defaults: { default_branch: 'main', worktree_setup_command: null, adr_dir: 'docs/adr' },
      },
    });
    const updated: RepoTemplate = {
      ...initial,
      name: 'Atualizado',
      updated_at: '2026-12-16T00:00:00Z',
      definition: {
        ...initial.definition,
        parameters: [
          {
            name: 'service',
            type: 'string',
            label: null,
            description: null,
            required: true,
            default: 'billing',
            options: null,
          },
        ],
      },
    };

    renderWithProviders(<EditorHarness initial={initial} updated={updated} />);

    const name = screen.getByLabelText('Nome do template *');
    await user.clear(name);
    await user.type(name, 'Rascunho local');
    expect(screen.getByLabelText('Valor padrão')).toHaveValue('api');

    await user.click(screen.getByRole('button', { name: 'Atualizar template' }));

    expect(screen.getByLabelText('Nome do template *')).toHaveValue('Atualizado');
    expect(screen.getByLabelText('Valor padrão')).toHaveValue('billing');
  });

  it('keeps the draft when a new template reference has the same id and version', async () => {
    const initial = makeRepoTemplate({
      id: 't-same-version',
      is_builtin: false,
      name: 'Original',
      definition: {
        parameters: [
          {
            name: 'service',
            type: 'string',
            label: null,
            description: null,
            required: true,
            default: 'api',
            options: null,
          },
        ],
        files: {},
        project_defaults: { default_branch: 'main', worktree_setup_command: null, adr_dir: 'docs/adr' },
      },
    });

    renderWithProviders(<EditorHarness initial={initial} updated={structuredClone(initial)} />);

    const name = screen.getByLabelText('Nome do template *');
    await user.clear(name);
    await user.type(name, 'Rascunho local');

    await user.click(screen.getByRole('button', { name: 'Atualizar template' }));

    expect(screen.getByLabelText('Nome do template *')).toHaveValue('Rascunho local');
    expect(screen.getByLabelText('Valor padrão')).toHaveValue('api');
  });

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

  it('shows the 409 conflict on the name field when creating', () => {
    renderEditor({ error: apiError(409, { code: 'conflict', detail: 'já existe' }) });

    expect(screen.getByText('Já existe um template com esse nome.')).toBeInTheDocument();
    expect(screen.getByLabelText('Nome do template *')).toHaveValue('');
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

  it('preserves parameters, files and project defaults from the JSON back to the form', async () => {
    const template = makeRepoTemplate({
      is_builtin: false,
      definition: {
        parameters: [
          {
            name: 'service',
            type: 'string',
            label: 'Serviço',
            description: null,
            required: true,
            default: 'api',
            options: null,
          },
          {
            name: 'flag',
            type: 'boolean',
            label: null,
            description: null,
            required: false,
            default: null,
            options: null,
          },
        ],
        files: { 'README.md': '# {{project_name}}\n' },
        project_defaults: { default_branch: 'develop', worktree_setup_command: 'npm ci', adr_dir: 'docs/adr' },
      },
    });
    renderEditor({ template });

    await user.click(screen.getByRole('tab', { name: 'JSON' }));
    const json = screen.getByLabelText('JSON do template') as HTMLTextAreaElement;
    const parsed = JSON.parse(json.value);
    parsed.description = 'Alterado no JSON';
    parsed.definition.project_defaults.adr_dir = 'docs/decisoes';
    fireEvent.change(json, { target: { value: JSON.stringify(parsed, null, 2) } });

    await user.click(screen.getByRole('tab', { name: 'Formulário' }));

    expect(screen.getByLabelText('Descrição do template')).toHaveValue('Alterado no JSON');
    expect(screen.getAllByLabelText('Nome do parâmetro *').map((input) => (input as HTMLInputElement).value)).toEqual([
      'service',
      'flag',
    ]);
    expect(
      screen.getAllByLabelText('Tipo do parâmetro').map((select) => (select as HTMLSelectElement).value),
    ).toEqual(['string', 'boolean']);
    expect(screen.getAllByLabelText('Valor padrão')[1]).toHaveValue('');
    expect(screen.getByLabelText('Caminho do arquivo *')).toHaveValue('README.md');
    expect(screen.getByLabelText('Branch padrão')).toHaveValue('develop');
    expect(screen.getByLabelText('Comando de setup do worktree')).toHaveValue('npm ci');
    expect(screen.getByLabelText('Diretório de ADRs')).toHaveValue('docs/decisoes');
  });

  it('blocks the return to the form when the JSON has an unknown key', async () => {
    renderEditor();

    await user.click(screen.getByRole('tab', { name: 'JSON' }));
    fireEvent.change(screen.getByLabelText('JSON do template'), {
      target: { value: JSON.stringify({ ...payload, extra: true }, null, 2) },
    });

    expect(screen.getByText(/conhecido\(s\) no JSON: "extra"/)).toBeInTheDocument();
    await user.click(screen.getByRole('tab', { name: 'Formulário' }));

    expect(screen.getByRole('tab', { name: 'JSON' })).toHaveAttribute('aria-selected', 'true');
    expect(screen.getByText(/conhecido\(s\) no JSON: "extra"/)).toBeInTheDocument();
  });

  it('keeps the three boolean defaults after returning from the JSON tab', async () => {
    renderEditor();

    await user.click(screen.getByRole('tab', { name: 'JSON' }));
    fireEvent.change(screen.getByLabelText('JSON do template'), {
      target: {
        value: JSON.stringify(
          {
            name: 'flags',
            definition: {
              parameters: [
                { name: 'sem_padrao', type: 'boolean', default: null },
                { name: 'ligado', type: 'boolean', default: true },
                { name: 'desligado', type: 'boolean', default: false },
              ],
              files: {},
              project_defaults: { default_branch: 'main', worktree_setup_command: null, adr_dir: 'docs/adr' },
            },
          },
          null,
          2,
        ),
      },
    });
    await user.click(screen.getByRole('tab', { name: 'Formulário' }));

    const defaults = screen.getAllByLabelText('Valor padrão').map((select) => (select as HTMLSelectElement).value);
    expect(defaults).toEqual(['', 'true', 'false']);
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
