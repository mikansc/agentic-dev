import { AxiosError } from 'axios';
import { errorCode, errorMessage } from '../../services/api';
import type {
  RepoTemplate,
  RepoTemplateCreate,
  RepoTemplateUpdate,
  TemplateDefinition,
  TemplateParameterSpec,
  TemplateParameterType,
} from '../../types/api';

/** One parameter being edited in the assisted form; `key` is the React identity of the row. */
export interface TemplateParameterDraft {
  key: string;
  name: string;
  type: TemplateParameterType;
  label: string;
  description: string;
  required: boolean;
  default: string | boolean | null;
  /** Newline-separated options, as typed in the assisted form. */
  options: string;
}

/** One file being edited in the assisted form; a map would lose the row while its path is retyped. */
export interface TemplateFileDraft {
  key: string;
  path: string;
  content: string;
}

/** Everything the hybrid editor mutates before turning it into the API payload (D14). */
export interface TemplateDraft {
  name: string;
  description: string;
  parameters: TemplateParameterDraft[];
  files: TemplateFileDraft[];
  defaultBranch: string;
  worktreeSetupCommand: string;
  adrDir: string;
}

/** Errors keyed by field (`name`, `defaultBranch`, `param.0.name`, `file.1.path`, …). */
export type TemplateErrors = Record<string, string>;

export interface MappedTemplateError {
  errors: TemplateErrors;
  general: string | null;
}

let draftKeyCounter = 0;

function nextDraftKey(): string {
  draftKeyCounter += 1;
  return `draft-${draftKeyCounter}`;
}

/** A fresh, empty draft for the "Novo template" form. */
export function blankTemplateDraft(): TemplateDraft {
  return {
    name: '',
    description: '',
    parameters: [],
    files: [],
    defaultBranch: 'main',
    worktreeSetupCommand: '',
    adrDir: 'docs/adr',
  };
}

/** A parameter row with the defaults the assisted form expects. */
export function blankParameterDraft(): TemplateParameterDraft {
  return {
    key: nextDraftKey(),
    name: '',
    type: 'string',
    label: '',
    description: '',
    required: false,
    default: '',
    options: '',
  };
}

/** A file row with the defaults the assisted form expects. */
export function blankFileDraft(): TemplateFileDraft {
  return { key: nextDraftKey(), path: '', content: '' };
}

/** Options of a select parameter: one per line, spaces trimmed, blank lines dropped. */
export function parseOptions(text: string): string[] {
  return text
    .split('\n')
    .map((option) => option.trim())
    .filter((option) => option !== '');
}

function nullable(value: string): string | null {
  return value.trim() === '' ? null : value.trim();
}

/** Turns the server definition into the assisted form state. */
export function definitionToDraft(
  definition: TemplateDefinition,
): Pick<TemplateDraft, 'parameters' | 'files' | 'defaultBranch' | 'worktreeSetupCommand' | 'adrDir'> {
  return {
    parameters: definition.parameters.map((parameter) => ({
      key: nextDraftKey(),
      name: parameter.name,
      type: parameter.type,
      label: parameter.label ?? '',
      description: parameter.description ?? '',
      required: parameter.required,
      default: parameter.default,
      options: (parameter.options ?? []).join('\n'),
    })),
    files: Object.entries(definition.files).map(([path, content]) => ({
      key: nextDraftKey(),
      path,
      content,
    })),
    defaultBranch: definition.project_defaults.default_branch,
    worktreeSetupCommand: definition.project_defaults.worktree_setup_command ?? '',
    adrDir: definition.project_defaults.adr_dir,
  };
}

/** Seeds the editor from an existing template, or with the blank draft when creating. */
export function templateToDraft(template?: RepoTemplate | null): TemplateDraft {
  if (!template) return blankTemplateDraft();
  return {
    name: template.name,
    description: template.description ?? '',
    ...definitionToDraft(template.definition),
  };
}

/** The `definition` object accepted by POST/PUT /repo-templates. */
export function draftToDefinition(draft: TemplateDraft): TemplateDefinition {
  return {
    parameters: draft.parameters.map((parameter) => ({
      name: parameter.name.trim(),
      type: parameter.type,
      label: nullable(parameter.label),
      description: nullable(parameter.description),
      required: parameter.required,
      default:
        parameter.type === 'boolean'
          ? typeof parameter.default === 'boolean'
            ? parameter.default
            : null
          : typeof parameter.default === 'string' && parameter.default !== ''
            ? parameter.default
            : null,
      options: parameter.type === 'select' ? parseOptions(parameter.options) : null,
    })),
    files: Object.fromEntries(draft.files.map((file) => [file.path.trim(), file.content])),
    project_defaults: {
      default_branch: draft.defaultBranch.trim(),
      worktree_setup_command: nullable(draft.worktreeSetupCommand),
      adr_dir: draft.adrDir.trim(),
    },
  };
}

/** Body of POST /repo-templates. */
export function draftToCreatePayload(draft: TemplateDraft): RepoTemplateCreate {
  return {
    name: draft.name.trim(),
    description: nullable(draft.description),
    definition: draftToDefinition(draft),
  };
}

/** Body of PUT /repo-templates/{id}; the built-in never sends `name` (D12). */
export function draftToUpdatePayload(draft: TemplateDraft, template: RepoTemplate): RepoTemplateUpdate {
  const body: RepoTemplateUpdate = {
    description: nullable(draft.description),
    definition: draftToDefinition(draft),
  };
  if (!template.is_builtin) body.name = draft.name.trim();
  return body;
}

/** JSON view of the full payload; server-managed fields are never included (D11). */
export function serializeTemplateDraft(draft: TemplateDraft): string {
  return JSON.stringify(draftToCreatePayload(draft), null, 2);
}

/** The parsed JSON is a complete create payload, ready to become the assisted form state. */
export function payloadToDraft(payload: RepoTemplateCreate): TemplateDraft {
  return {
    name: payload.name,
    description: payload.description ?? '',
    ...definitionToDraft(payload.definition),
  };
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null && !Array.isArray(value);
}

/** Server-managed fields accepted at the root; they are dropped when the payload is rebuilt (D11). */
const ROOT_FIELDS = new Set(['name', 'description', 'definition', 'id', 'is_builtin', 'created_at', 'updated_at']);
const DEFINITION_FIELDS = new Set(['parameters', 'files', 'project_defaults']);
const PROJECT_DEFAULTS_FIELDS = new Set(['default_branch', 'worktree_setup_command', 'adr_dir']);
const PARAMETER_FIELDS = new Set(['name', 'type', 'label', 'description', 'required', 'default', 'options']);

function unknownKeysError(record: Record<string, unknown>, allowed: ReadonlySet<string>, scope: string): string | null {
  const unknown = Object.keys(record).filter((key) => !allowed.has(key));
  if (unknown.length === 0) return null;
  const fields = unknown.map((key) => `"${key}"`).join(', ');
  return `Campo(s) desconhecido(s) ${scope}: ${fields}. Remova-os para continuar.`;
}

type ParameterParseResult = { parameter: TemplateParameterSpec } | { error: string };

function parseParameterJson(item: unknown, index: number): ParameterParseResult {
  const label = `O parâmetro ${index + 1}`;
  if (!isRecord(item)) return { error: `${label} precisa ser um objeto.` };
  if (typeof item.name !== 'string') return { error: `${label} precisa ter "name" como texto.` };
  const unknownParameterKey = unknownKeysError(item, PARAMETER_FIELDS, `no parâmetro "${item.name}"`);
  if (unknownParameterKey) return { error: unknownParameterKey };
  if (item.type !== 'string' && item.type !== 'boolean' && item.type !== 'select') {
    return { error: `${label} precisa ter "type" igual a "string", "boolean" ou "select".` };
  }
  if (item.label !== undefined && item.label !== null && typeof item.label !== 'string') {
    return { error: `O "label" do parâmetro "${item.name}" precisa ser um texto ou null.` };
  }
  if (item.description !== undefined && item.description !== null && typeof item.description !== 'string') {
    return { error: `A "description" do parâmetro "${item.name}" precisa ser um texto ou null.` };
  }
  if (item.required !== undefined && typeof item.required !== 'boolean') {
    return { error: `O "required" do parâmetro "${item.name}" precisa ser booleano.` };
  }
  if (item.default !== undefined && item.default !== null && typeof item.default !== 'string' && typeof item.default !== 'boolean') {
    return { error: `O "default" do parâmetro "${item.name}" precisa ser texto, booleano ou null.` };
  }
  if (
    item.options !== undefined &&
    item.options !== null &&
    (!Array.isArray(item.options) || item.options.some((option) => typeof option !== 'string'))
  ) {
    return { error: `As "options" do parâmetro "${item.name}" precisam ser uma lista de textos.` };
  }

  const options = item.options === undefined || item.options === null ? null : (item.options as string[]);
  let cleanedOptions: string[] | null = null;
  if (item.type === 'select') {
    if (!options || options.length === 0) {
      return { error: `O parâmetro "${item.name}" do tipo "select" precisa ter "options" com ao menos uma opção.` };
    }
    const seen = new Set<string>();
    cleanedOptions = [];
    for (const option of options) {
      const trimmed = option.trim();
      if (trimmed === '') {
        return { error: `As "options" do parâmetro "${item.name}" não podem conter opções vazias.` };
      }
      if (seen.has(trimmed)) {
        return { error: `A opção "${trimmed}" está repetida nas "options" do parâmetro "${item.name}".` };
      }
      seen.add(trimmed);
      cleanedOptions.push(trimmed);
    }
    if (item.default !== undefined && item.default !== null) {
      if (typeof item.default !== 'string') {
        return { error: `O "default" do parâmetro "${item.name}" precisa ser texto ou null.` };
      }
      if (!seen.has(item.default)) {
        return { error: `O "default" do parâmetro "${item.name}" precisa ser uma das "options".` };
      }
    }
  } else if (options !== null) {
    return { error: `As "options" do parâmetro "${item.name}" só são permitidas no tipo "select".` };
  } else if (item.default !== undefined && item.default !== null) {
    if (item.type === 'boolean' && typeof item.default !== 'boolean') {
      return { error: `O "default" do parâmetro "${item.name}" precisa ser booleano ou null.` };
    }
    if (item.type === 'string' && typeof item.default !== 'string') {
      return { error: `O "default" do parâmetro "${item.name}" precisa ser texto ou null.` };
    }
  }

  return {
    parameter: {
      name: item.name,
      type: item.type,
      label: (item.label as string | null | undefined) ?? null,
      description: (item.description as string | null | undefined) ?? null,
      required: (item.required as boolean | undefined) ?? false,
      default: (item.default as string | boolean | null | undefined) ?? null,
      options: cleanedOptions,
    },
  };
}

type TemplateJsonParseResult =
  | { ok: true; payload: RepoTemplateCreate; error?: never }
  | { ok: false; payload?: never; error: string };

/**
 * Parses the raw JSON tab into the full create payload (D11, D14).
 *
 * Server-managed fields at the root (`id`, `is_builtin`, timestamps) are accepted and discarded; any other
 * unknown field is reported inline instead of being silently dropped, and blocks the switch back to the
 * assisted form.
 */
export function parseTemplateJson(text: string): TemplateJsonParseResult {
  const failure = (message: string): TemplateJsonParseResult => ({ ok: false, error: message });
  let raw: unknown;
  try {
    raw = JSON.parse(text);
  } catch (error) {
    const detail = error instanceof Error ? error.message : 'verifique a sintaxe.';
    return failure(`JSON inválido: ${detail}`);
  }
  if (!isRecord(raw)) {
    return failure('O JSON precisa ser um objeto com "name", "description" e "definition".');
  }
  const unknownRootKey = unknownKeysError(raw, ROOT_FIELDS, 'no JSON');
  if (unknownRootKey) return failure(unknownRootKey);
  if (typeof raw.name !== 'string' || raw.name.trim() === '') {
    return failure('Informe o nome do template em "name".');
  }
  if (raw.description !== undefined && raw.description !== null && typeof raw.description !== 'string') {
    return failure('"description" precisa ser um texto ou null.');
  }
  if (!isRecord(raw.definition)) {
    return failure('O campo "definition" precisa ser um objeto.');
  }
  const unknownDefinitionKey = unknownKeysError(raw.definition, DEFINITION_FIELDS, 'em "definition"');
  if (unknownDefinitionKey) return failure(unknownDefinitionKey);

  const parametersRaw = raw.definition.parameters ?? [];
  if (!Array.isArray(parametersRaw)) {
    return failure('"definition.parameters" precisa ser uma lista.');
  }
  const parameters: TemplateParameterSpec[] = [];
  for (const [index, item] of parametersRaw.entries()) {
    const parsed = parseParameterJson(item, index);
    if ('error' in parsed) return failure(parsed.error);
    parameters.push(parsed.parameter);
  }

  const filesRaw = raw.definition.files ?? {};
  if (!isRecord(filesRaw)) {
    return failure('"definition.files" precisa ser um objeto de caminhos para textos.');
  }
  const files: Record<string, string> = {};
  for (const [path, content] of Object.entries(filesRaw)) {
    if (typeof content !== 'string') {
      return failure(`O conteúdo do arquivo "${path}" precisa ser um texto.`);
    }
    files[path] = content;
  }

  const defaultsRaw = raw.definition.project_defaults ?? {};
  if (!isRecord(defaultsRaw)) {
    return failure('"definition.project_defaults" precisa ser um objeto.');
  }
  const unknownDefaultsKey = unknownKeysError(
    defaultsRaw,
    PROJECT_DEFAULTS_FIELDS,
    'em "definition.project_defaults"',
  );
  if (unknownDefaultsKey) return failure(unknownDefaultsKey);
  const defaultBranch = defaultsRaw.default_branch ?? 'main';
  if (typeof defaultBranch !== 'string' || defaultBranch.trim() === '') {
    return failure('"definition.project_defaults.default_branch" precisa ser um texto não vazio.');
  }
  const setup = defaultsRaw.worktree_setup_command ?? null;
  if (setup !== null && typeof setup !== 'string') {
    return failure('"definition.project_defaults.worktree_setup_command" precisa ser um texto ou null.');
  }
  const adrDir = defaultsRaw.adr_dir ?? 'docs/adr';
  if (typeof adrDir !== 'string') {
    return failure('"definition.project_defaults.adr_dir" precisa ser um texto.');
  }

  return {
    ok: true,
    payload: {
      name: raw.name.trim(),
      description: raw.description ?? null,
      definition: {
        parameters,
        files,
        project_defaults: {
          default_branch: defaultBranch,
          worktree_setup_command: setup,
          adr_dir: adrDir,
        },
      },
    },
  };
}

/**
 * Minimal local validation (D15): the backend owns the schema rules, so this only blocks what would make
 * the payload incoherent (empty required values, duplicate rows, a select default outside its options).
 */
export function validateTemplateDraft(draft: TemplateDraft, template?: RepoTemplate | null): TemplateErrors {
  const errors: TemplateErrors = {};
  const name = draft.name.trim();
  if (name === '') {
    errors.name = 'Informe o nome do template.';
  } else if (name.length > 200) {
    errors.name = 'O nome deve ter no máximo 200 caracteres.';
  } else if (template?.is_builtin && name !== template.name) {
    // The server answers 409 template_protected; catching it here keeps the JSON tab consistent (D12).
    errors.name = 'O nome do template embutido não pode ser alterado.';
  }
  if (draft.description.length > 2000) {
    errors.description = 'A descrição deve ter no máximo 2000 caracteres.';
  }

  const seenParameters = new Set<string>();
  draft.parameters.forEach((parameter, index) => {
    const parameterName = parameter.name.trim();
    if (parameterName === '') {
      errors[`param.${index}.name`] = 'Informe o nome do parâmetro.';
    } else if (seenParameters.has(parameterName)) {
      errors[`param.${index}.name`] = 'Já existe um parâmetro com esse nome.';
    } else {
      seenParameters.add(parameterName);
    }
    if (parameter.type === 'select') {
      const options = parseOptions(parameter.options);
      if (options.length === 0) {
        errors[`param.${index}.options`] = 'Informe ao menos uma opção, uma por linha.';
      }
      const value = parameter.default;
      if (typeof value === 'boolean' || (typeof value === 'string' && value !== '' && !options.includes(value))) {
        errors[`param.${index}.default`] = 'O valor padrão precisa ser uma das opções.';
      }
    }
  });

  const seenPaths = new Map<string, number>();
  draft.files.forEach((file, index) => {
    const path = file.path.trim();
    if (path === '') {
      errors[`file.${index}.path`] = 'Informe o caminho do arquivo.';
      return;
    }
    const firstIndex = seenPaths.get(path);
    if (firstIndex !== undefined) {
      errors[`file.${index}.path`] = `O caminho "${path}" já é usado pelo arquivo ${firstIndex + 1}.`;
    } else {
      seenPaths.set(path, index);
    }
  });

  if (draft.defaultBranch.trim() === '') errors.defaultBranch = 'Informe a branch padrão.';
  if (draft.adrDir.trim() === '') errors.adrDir = 'Informe o diretório de ADRs.';
  if (draft.worktreeSetupCommand.length > 2000) {
    errors.worktreeSetupCommand = 'O comando deve ter no máximo 2000 caracteres.';
  }
  return errors;
}

function cleanServerMessage(message: string): string {
  return message.replace(/^Value error,\s*/i, '');
}

/** Places one FastAPI error (`loc`) on the same field keys the assisted form renders. */
function applyLoc(errors: TemplateErrors, loc: unknown[], message: string): void {
  const path = loc.filter((part): part is string | number => typeof part === 'string' || typeof part === 'number');
  let index = path[0] === 'body' ? 1 : 0;
  const root = path[index];
  if (root === 'name') {
    errors.name = message;
    return;
  }
  if (root === 'description') {
    errors.description = message;
    return;
  }
  if (root !== 'definition') {
    errors.form = errors.form ? `${errors.form} ${message}` : message;
    return;
  }
  const section = path[index + 1];
  if (section === 'parameters') {
    const parameterIndex = path[index + 2];
    if (typeof parameterIndex === 'number') {
      const field = path[index + 3];
      errors[typeof field === 'string' ? `param.${parameterIndex}.${field}` : `param.${parameterIndex}`] = message;
    } else {
      errors.parameters = message;
    }
    return;
  }
  if (section === 'files') {
    errors.files = message;
    return;
  }
  if (section === 'project_defaults') {
    const field = path[index + 2];
    if (field === 'default_branch') errors.defaultBranch = message;
    else if (field === 'adr_dir') errors.adrDir = message;
    else if (field === 'worktree_setup_command') errors.worktreeSetupCommand = message;
    else errors.defaults = message;
    return;
  }
  errors.definition = message;
}

/**
 * Maps a failed write onto form fields: FastAPI 422 `detail[]` entries by `loc`, duplicate names and the
 * protected built-in from their `code`. Anything unmapped is surfaced as a general message (D15).
 */
export function mapTemplateApiError(error: unknown): MappedTemplateError {
  const errors: TemplateErrors = {};
  const code = errorCode(error);
  if (code === 'template_protected') {
    errors.name = 'O nome do template embutido não pode ser alterado.';
    return { errors, general: null };
  }
  if (code === 'conflict') {
    errors.name = 'Já existe um template com esse nome.';
    return { errors, general: null };
  }
  if (error instanceof AxiosError) {
    const detail = (error.response?.data as { detail?: unknown } | undefined)?.detail;
    if (Array.isArray(detail)) {
      for (const item of detail) {
        if (!isRecord(item)) continue;
        const message = typeof item.msg === 'string' ? cleanServerMessage(item.msg) : errorMessage(error);
        applyLoc(errors, Array.isArray(item.loc) ? item.loc : [], message);
      }
      if (Object.keys(errors).length > 0) return { errors, general: null };
    }
  }
  return { errors, general: errorMessage(error) };
}
