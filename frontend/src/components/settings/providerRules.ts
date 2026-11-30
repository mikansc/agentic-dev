import { AxiosError } from 'axios';
import { errorCode, errorField, errorMessage, type ApiErrorBody } from '../../services/api';
import type {
  ProviderKind,
  ProviderProfile,
  ProviderProfileCreate,
  ProviderProfileModelRef,
  ProviderProfileUpdate,
} from '../../types/api';

/** Client-side copy of the server rules for provider profiles (backend app.schemas.provider_profiles). */
export const MAX_PROFILE_NAME = 200;
export const MAX_PROFILE_URL = 500;
export const MAX_PROFILE_TOKEN = 500;

export const PROVIDER_OPTIONS: { value: ProviderKind; label: string }[] = [
  { value: 'anthropic', label: 'Anthropic' },
  { value: 'openai', label: 'OpenAI' },
  { value: 'gemini', label: 'Gemini' },
  { value: 'deepseek', label: 'DeepSeek' },
  { value: 'openrouter', label: 'OpenRouter' },
  { value: 'ollama', label: 'Ollama' },
  { value: 'openai_compatible', label: 'OpenAI Compatível (Custom)' },
];

export function providerLabel(provider: ProviderKind = 'anthropic'): string {
  return PROVIDER_OPTIONS.find((option) => option.value === provider)?.label ?? provider;
}

export function requiresBaseUrl(provider: ProviderKind): boolean {
  return provider === 'ollama' || provider === 'openai_compatible';
}

export interface ProviderForm {
  name: string;
  provider: ProviderKind;
  base_url: string;
  token: string;
}

export interface ProviderFormErrors {
  name?: string;
  provider?: string;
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

/**
 * An http(s) URL with a host and no credentials: the token travels apart, never inside the URL.
 * Cloud providers have a known official endpoint, so an empty URL is valid; Ollama and custom compatible endpoints require one.
 */
export function profileUrlError(value: string, provider: ProviderKind = 'anthropic'): string | null {
  const url = value.trim();
  if (!url) return requiresBaseUrl(provider) ? 'Informe a URL base.' : null;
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
  const baseUrl = form.base_url.trim();
  return {
    name: form.name.trim(),
    provider: form.provider,
    base_url: baseUrl || null,
    token: form.token.trim(),
  };
}

/** What differs from the saved value, trimmed. */
function changed(saved: string, typed: string): string | undefined {
  const trimmed = typed.trim();
  return trimmed === saved ? undefined : trimmed;
}

/** Body of the PATCH: only what changed. The token goes only when filled: an empty field keeps the stored token (D1). */
export function profileChanges(profile: ProviderProfile, form: ProviderForm): ProviderProfileUpdate {
  const name = changed(profile.name, form.name);
  const savedProvider = profile.provider ?? 'anthropic';
  const providerChanged = form.provider !== savedProvider;
  const savedUrl = profile.base_url ?? '';
  const typedUrl = form.base_url.trim();
  const urlChanged = typedUrl !== savedUrl;
  const token = form.token.trim();
  return {
    ...(name === undefined ? {} : { name }),
    ...(providerChanged ? { provider: form.provider } : {}),
    ...(urlChanged ? { base_url: typedUrl || null } : {}),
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

const FIELDS = ['name', 'provider', 'base_url', 'token'] as const;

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
  if (errorCode(error) === 'provider_profile_claude_models') {
    const models = errorField<ProviderProfileModelRef[]>(error, 'models') ?? [];
    const list = models.map((m) => `${m.title} (${m.identifier})`).join(', ');
    return {
      general: list
        ? `Este perfil possui modelos Claude vinculados (${list}) e deve permanecer com o provedor Anthropic.`
        : 'Este perfil possui modelos Claude vinculados e deve permanecer com o provedor Anthropic.',
    };
  }
  if (error instanceof AxiosError && error.response?.status === 409) {
    return { name: 'Já existe um perfil com este nome.' };
  }
  return { general: errorMessage(error) };
}
