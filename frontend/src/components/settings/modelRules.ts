import { AxiosError } from 'axios';
import { errorCode, errorMessage, type ApiErrorBody } from '../../services/api';
import type { CatalogModel, CatalogModelUsage, ModelInput } from '../../types/api';

/** Client-side copy of the server rules for catalog entries (backend app.schemas.model_catalog). */
export const MAX_MODEL_TITLE = 200;
export const MAX_MODEL_IDENTIFIER = 200;

export interface ModelForm {
  title: string;
  identifier: string;
}

export interface ModelFormErrors {
  title?: string;
  identifier?: string;
  general?: string;
}

export function titleError(title: string): string | null {
  const trimmed = title.trim();
  if (!trimmed) return 'Informe o título.';
  if (trimmed.length > MAX_MODEL_TITLE) return `Use no máximo ${MAX_MODEL_TITLE} caracteres.`;
  return null;
}

/** The runner passes the identifier to the CLI as is: no whitespace or control characters, no leading `-`. */
export function identifierError(identifier: string): string | null {
  const trimmed = identifier.trim();
  if (!trimmed) return 'Informe o identificador.';
  if (trimmed.length > MAX_MODEL_IDENTIFIER) return `Use no máximo ${MAX_MODEL_IDENTIFIER} caracteres.`;
  if (/[\s\p{C}\p{Z}]/u.test(trimmed)) return 'Não use espaços nem caracteres de controle.';
  if (trimmed.startsWith('-')) return 'Não comece com "-".';
  return null;
}

/** What differs from the saved value, trimmed. An untouched field stays out even if it was imported with stray spaces. */
function changed(saved: string, typed: string): string | undefined {
  const trimmed = typed.trim();
  return typed === saved || trimmed === saved ? undefined : trimmed;
}

/** Body of the PATCH: only the fields that changed, since the API validates every identifier it receives. */
export function modelChanges(model: CatalogModel, form: ModelForm): Partial<ModelInput> {
  const title = changed(model.title, form.title);
  const identifier = changed(model.identifier, form.identifier);
  return { ...(title === undefined ? {} : { title }), ...(identifier === undefined ? {} : { identifier }) };
}

/** "3 agentes em 2 projetos". */
export function usageSummary(usages: CatalogModelUsage[]): string {
  const projects = new Set(usages.map((usage) => usage.project_id)).size;
  return `${usages.length} ${usages.length === 1 ? 'agente' : 'agentes'} em ${projects} ${projects === 1 ? 'projeto' : 'projetos'}`;
}

export function modelDeleteError(error: unknown): string {
  const code = errorCode(error);
  if (code === 'model_in_use') return 'Este modelo passou a ser usado por agentes. Digite o título para confirmar a exclusão.';
  if (code === 'validation_error') return 'O título digitado não coincide com o título atual do modelo.';
  return errorMessage(error);
}

/** Where to show a failed write. The API answers conflicts with a generic code, so only `detail` names the field. */
export function modelWriteErrors(error: unknown): ModelFormErrors {
  const message = errorMessage(error);
  if (message === 'Model title already in use') return { title: 'Já existe um modelo com este título.' };
  if (message === 'Model identifier already in use') return { identifier: 'Já existe um modelo com este identificador.' };
  if (message === 'Model title or identifier already in use') {
    return { general: 'Já existe um modelo com este título ou identificador.' };
  }
  if (error instanceof AxiosError && error.response?.status === 422) {
    const detail = (error.response.data as ApiErrorBody | undefined)?.detail;
    const errors: ModelFormErrors = {};
    for (const item of (Array.isArray(detail) ? detail : []) as { loc?: unknown[]; msg: string }[]) {
      const field = item.loc?.[1];
      if (field === 'title' || field === 'identifier') errors[field] ??= item.msg;
    }
    if (Object.keys(errors).length) return errors;
  }
  return { general: message };
}
