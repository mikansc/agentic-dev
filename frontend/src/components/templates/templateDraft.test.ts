import { AxiosError, AxiosHeaders } from 'axios';
import { makeRepoTemplate } from '../../test/factories';
import type { TemplateDefinition } from '../../types/api';
import {
  draftToCreatePayload,
  draftToDefinition,
  draftToUpdatePayload,
  mapTemplateApiError,
  parseTemplateJson,
  serializeTemplateDraft,
  templateToDraft,
  validateTemplateDraft,
} from './templateDraft';

const DEFINITION: TemplateDefinition = {
  parameters: [
    {
      name: 'service',
      type: 'string',
      label: 'Serviço',
      description: 'Nome do serviço.',
      required: true,
      default: 'api',
      options: null,
    },
    {
      name: 'language',
      type: 'select',
      label: null,
      description: null,
      required: false,
      default: 'node',
      options: ['node', 'python'],
    },
  ],
  files: {
    'README.md': '# {{project_name}}\n',
    'src/{{service}}/index.ts': 'export const name = "{{service}}";\n',
  },
  project_defaults: { default_branch: 'develop', worktree_setup_command: 'npm ci', adr_dir: 'docs/adr' },
};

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

describe('template editor conversion', () => {
  it('round-trips a template definition through the assisted draft', () => {
    const template = makeRepoTemplate({ definition: DEFINITION });
    const draft = templateToDraft(template);

    expect(draft.name).toBe('em branco');
    expect(draft.description).toContain('Template inicial');
    expect(draft.parameters[1]).toMatchObject({
      name: 'language',
      type: 'select',
      default: 'node',
      options: 'node\npython',
      label: '',
    });
    expect(draft.files.map((file) => file.path)).toEqual(['README.md', 'src/{{service}}/index.ts']);
    expect(draft.defaultBranch).toBe('develop');
    expect(draft.worktreeSetupCommand).toBe('npm ci');

    expect(draftToDefinition(draft)).toEqual(DEFINITION);
  });

  it('preserves the three boolean default states through the draft round-trip', () => {
    const definition: TemplateDefinition = {
      parameters: [
        { name: 'sem_padrao', type: 'boolean', label: null, description: null, required: false, default: null, options: null },
        { name: 'ligado', type: 'boolean', label: null, description: null, required: false, default: true, options: null },
        { name: 'desligado', type: 'boolean', label: null, description: null, required: false, default: false, options: null },
      ],
      files: {},
      project_defaults: { default_branch: 'main', worktree_setup_command: null, adr_dir: 'docs/adr' },
    };
    const draft = templateToDraft(makeRepoTemplate({ definition }));

    expect(draft.parameters.map((parameter) => parameter.default)).toEqual([null, true, false]);
    expect(draftToDefinition(draft)).toEqual(definition);
  });

  it('builds a create payload and omits the name when updating the built-in template', () => {
    const draft = templateToDraft(makeRepoTemplate({ definition: DEFINITION }));
    draft.name = 'serviço HTTP';

    expect(draftToCreatePayload(draft).name).toBe('serviço HTTP');

    const builtin = makeRepoTemplate({ name: 'em branco', is_builtin: true });
    const update = draftToUpdatePayload(draft, builtin);
    expect(update.name).toBeUndefined();
    expect(update.definition).toEqual(DEFINITION);

    const custom = makeRepoTemplate({ id: 't-custom', is_builtin: false });
    expect(draftToUpdatePayload(draft, custom).name).toBe('serviço HTTP');
  });

  it('serializes only the writable fields and accepts server fields when parsing back', () => {
    const draft = templateToDraft(makeRepoTemplate({ definition: DEFINITION }));
    const text = serializeTemplateDraft(draft);
    const json = JSON.parse(text);

    expect(Object.keys(json)).toEqual(['name', 'description', 'definition']);
    expect(json).not.toHaveProperty('id');
    expect(json).not.toHaveProperty('is_builtin');

    json.id = 't-1';
    json.is_builtin = true;
    json.created_at = '2026-12-15T00:00:00Z';
    const parsed = parseTemplateJson(JSON.stringify(json));
    expect(parsed.error).toBeUndefined();
    expect(parsed.payload).toEqual(draftToCreatePayload(draft));
  });

  it('trims file paths in the payload and still flags duplicates after trimming', () => {
    const draft = templateToDraft(makeRepoTemplate({ definition: { ...DEFINITION, files: {} } }));
    draft.files = [
      { key: 'f1', path: '  README.md  ', content: 'a' },
      { key: 'f2', path: 'docs/adr/0001.md', content: 'b' },
    ];

    expect(draftToDefinition(draft).files).toEqual({
      'README.md': 'a',
      'docs/adr/0001.md': 'b',
    });

    draft.files[1]!.path = ' README.md ';
    expect(validateTemplateDraft(draft)['file.1.path']).toBe(
      'O caminho "README.md" já é usado pelo arquivo 1.',
    );
  });

  it('rejects unknown keys at every level instead of discarding them', () => {
    const parse = (payload: object) => parseTemplateJson(JSON.stringify(payload));

    expect(parse({ name: 'x', extra: 1, definition: {} }).error).toMatch(
      /conhecido\(s\) no JSON: "extra"/,
    );
    expect(
      parse({ name: 'x', definition: { parameters: [], files: {}, project_defaults: {}, extra: true } }).error,
    ).toMatch(/conhecido\(s\) em "definition": "extra"/);
    expect(
      parse({ name: 'x', definition: { project_defaults: { adr_dir: 'docs/adr', extra: true } } }).error,
    ).toMatch(/project_defaults": "extra"/);
    expect(
      parse({ name: 'x', definition: { parameters: [{ name: 'p', type: 'string', extra: true }] } }).error,
    ).toMatch(/no parâmetro "p": "extra"/);
    expect(parse({ name: 'x', z: 1, a: 2, definition: {} }).error).toMatch(/"z", "a"/);
  });

  it('reports invalid JSON and shape errors inline', () => {
    expect(parseTemplateJson('{ "name": ').error).toMatch(/JSON inválido/);
    expect(parseTemplateJson('[]').error).toMatch(/precisa ser um objeto/);
    expect(parseTemplateJson('{"name":"","definition":{}}').error).toMatch(/Informe o nome/);
    expect(parseTemplateJson('{"name":"x","definition":{"files":{"a.txt":1}}}').error).toMatch(
      /conteúdo do arquivo "a.txt"/,
    );
    expect(
      parseTemplateJson('{"name":"x","definition":{"parameters":[{"name":"p","type":"number"}]}}').error,
    ).toMatch(/type/);
  });

  it('rejects parameter defaults and options incompatible with the declared type', () => {
    const payload = (parameter: object) =>
      JSON.stringify({ name: 'x', definition: { parameters: [{ name: 'p', ...parameter }] } });

    expect(parseTemplateJson(payload({ type: 'string', default: true })).error).toMatch(/texto ou null/);
    expect(parseTemplateJson(payload({ type: 'boolean', default: 'sim' })).error).toMatch(
      /booleano ou null/,
    );
    expect(parseTemplateJson(payload({ type: 'select', options: ['a'], default: 'b' })).error).toMatch(
      /uma das "options"/,
    );
    expect(parseTemplateJson(payload({ type: 'select' })).error).toMatch(/ao menos uma opção/);
    expect(parseTemplateJson(payload({ type: 'string', options: ['a'] })).error).toMatch(
      /só são permitidas no tipo "select"/,
    );

    const valid = parseTemplateJson(payload({ type: 'select', options: ['a', 'b'], default: 'a' }));
    expect(valid.error).toBeUndefined();
    expect(valid.payload?.definition.parameters[0]?.default).toBe('a');
  });

  it('validates the minimum needed for the form and flags a built-in rename', () => {
    const draft = templateToDraft(makeRepoTemplate());
    draft.name = '  ';
    draft.parameters.push({
      key: 'p1',
      name: 'env',
      type: 'select',
      label: '',
      description: '',
      required: false,
      default: 'prod',
      options: '',
    });
    draft.files.push({ key: 'f1', path: '', content: '' });
    draft.defaultBranch = '';

    const errors = validateTemplateDraft(draft);
    expect(errors.name).toBe('Informe o nome do template.');
    expect(errors['param.0.options']).toMatch(/ao menos uma opção/);
    expect(errors['param.0.default']).toMatch(/uma das opções/);
    expect(errors['file.0.path']).toBe('Informe o caminho do arquivo.');
    expect(errors.defaultBranch).toBe('Informe a branch padrão.');

    draft.name = 'outro nome';
    expect(validateTemplateDraft(draft, makeRepoTemplate({ is_builtin: true })).name).toBe(
      'O nome do template embutido não pode ser alterado.',
    );
  });

  it('maps FastAPI 422 errors back to the form fields without dropping the server message', () => {
    const mapped = mapTemplateApiError(
      apiError(422, {
        detail: [
          { loc: ['body', 'name'], msg: 'String should have at least 1 character' },
          {
            loc: ['body', 'definition', 'files'],
            msg: "Value error, file path must not contain '.', '..' or empty segments",
          },
          {
            loc: ['body', 'definition', 'parameters', 1, 'name'],
            msg: "Value error, parameter name 'repo_name' collides with built-in variable",
          },
          { loc: ['body', 'definition', 'project_defaults', 'adr_dir'], msg: 'Value error, adr_dir escapes' },
        ],
      }),
    );

    expect(mapped.general).toBeNull();
    expect(mapped.errors.name).toBe('String should have at least 1 character');
    expect(mapped.errors.files).toBe("file path must not contain '.', '..' or empty segments");
    expect(mapped.errors['param.1.name']).toBe("parameter name 'repo_name' collides with built-in variable");
    expect(mapped.errors.adrDir).toBe('adr_dir escapes');
  });

  it('maps duplicate names and the protected built-in to the name field', () => {
    const conflict = mapTemplateApiError(apiError(409, { code: 'conflict', detail: 'already in use' }));
    expect(conflict.errors.name).toBe('Já existe um template com esse nome.');

    const protectedError = mapTemplateApiError(
      apiError(409, { code: 'template_protected', detail: 'Built-in cannot be renamed' }),
    );
    expect(protectedError.errors.name).toBe('O nome do template embutido não pode ser alterado.');
  });

  it('falls back to a general message for errors without a field location', () => {
    const mapped = mapTemplateApiError(apiError(500, { detail: 'Internal error' }));
    expect(mapped.errors).toEqual({});
    expect(mapped.general).toBe('Internal error');
  });
});
