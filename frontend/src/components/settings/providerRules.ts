import { AxiosError } from 'axios';
import { errorCode, errorField, errorMessage, type ApiErrorBody } from '../../services/api';
import type { ProviderProfile, ProviderProfileCreate, ProviderProfileModelRef, ProviderProfileUpdate } from '../../types/api';

/** Client-side copy of the server rules for provider profiles (backend app.schemas.provider_profiles). */
export const MAX_PROFILE_NAME = 200;
export const MAX_PROFILE_URL = 500;
export const MAX_PROFILE_TOKEN = 500;

export interface ProviderForm {
  name: string;
  base_url: string;
  token: string;
}

export interface ProviderFormErrors {
  name?: string;
  base_url?: string;
  token?: string;
  general?: string;
}

export function profileNameError(name: string): string | null {
  const trimmed = name.trim();
  if (!trimmed) return 'Informe o nome.';
  if (trimmed.length > MAX_PROFILE_NAME) return `Use no máximo ${MAX_PROFILE_NAME} caracteres.`;
  return null;
}

/** An http(s) URL with a host and no credentials: the token travels apart, never inside the URL. */
export function profileUrlError(value: string): string | null {
  const url = value.trim();
  if (!url) return 'Informe a URL.';
  if (url.length > MAX_PROFILE_URL) return `Use no máximo ${MAX_PROFILE_URL} caracteres.`;
  if (/[\s\p{C}\p{Z}]/u.test(url)) return 'Não use espaços nem caracteres de controle.';
  if (!/^https?:\/\//i.test(url)) return 'Comece com http:// ou https://.';
  let parsed: URL;
  try {
    parsed = new URL(url);
  } catch {
    return 'Informe uma URL válida.';
  }
  if (!parsed.hostname) return 'Informe o host da URL.';
  if (parsed.username || parsed.password) return 'Não inclua credenciais na URL.';
  return null;
}

/** Required on creation; on edition an empty token is fine, since it keeps the stored one. */
export function profileTokenError(token: string, required: boolean): string | null {
  const trimmed = token.trim();
  if (!trimmed) return required ? 'Informe o token.' : null;
  if (trimmed.length > MAX_PROFILE_TOKEN) return `Use no máximo ${MAX_PROFILE_TOKEN} caracteres.`;
  return null;
}

export function profileCreateBody(form: ProviderForm): ProviderProfileCreate {
  return { name: form.name.trim(), base_url: form.base_url.trim(), token: form.token.trim() };
}

/** What differs from the saved value, trimmed. */
function changed(saved: string, typed: string): string | undefined {
  const trimmed = typed.trim();
  return trimmed === saved ? undefined : trimmed;
}

/** Body of the PATCH: only what changed. The token goes only when filled: an empty field keeps the stored token (D1). */
export function profileChanges(profile: ProviderProfile, form: ProviderForm): ProviderProfileUpdate {
  const name = changed(profile.name, form.name);
  const base_url = changed(profile.base_url, form.base_url);
  const token = form.token.trim();
  return {
    ...(name === undefined ? {} : { name }),
    ...(base_url === undefined ? {} : { base_url }),
    ...(token ? { token } : {}),
  };
}

/** The models that block a delete, from the 409 body; empty when the error is something else. */
export function profileInUseModels(error: unknown): ProviderProfileModelRef[] {
  return errorCode(error) === 'provider_profile_in_use' ? (errorField<ProviderProfileModelRef[]>(error, 'models') ?? []) : [];
}

export function profileDeleteError(error: unknown): string {
  if (errorCode(error) === 'provider_profile_in_use') {
    return 'Este perfil é usado por modelos do catálogo. Desvincule os modelos para poder excluí-lo.';
  }
  return errorMessage(error);
}

const FIELDS = ['name', 'base_url', 'token'] as const;

/** Where to show a failed write: a 422 names the field in `loc`; a 409 on the name belongs to the name field. */
export function profileWriteErrors(error: unknown): ProviderFormErrors {
  if (error instanceof AxiosError && error.response?.status === 422) {
    const detail = (error.response.data as ApiErrorBody | undefined)?.detail;
    const errors: ProviderFormErrors = {};
    for (const item of (Array.isArray(detail) ? detail : []) as { loc?: unknown[]; msg: string }[]) {
      const field = item.loc?.[1];
      const known = FIELDS.find((name) => name === field);
      if (known) errors[known] ??= item.msg;
    }
    if (Object.keys(errors).length) return errors;
  }
  if (error instanceof AxiosError && error.response?.status === 409) {
    return { name: 'Já existe um perfil com este nome.' };
  }
  return { general: errorMessage(error) };
}
