import { AxiosError } from 'axios';
import { errorCode, errorField, errorMessage, type ApiErrorBody } from '../../services/api';
import type {
  CatalogModel,
  CatalogModelUsage,
  InstructorMode,
  ModelHarness,
  ModelInput,
  ProviderProfile,
  StructuredOutputTestResult,
} from '../../types/api';

/** Client-side copy of the server rules for catalog entries (backend app.schemas.model_catalog). */
export const MAX_MODEL_TITLE = 200;
export const MAX_MODEL_IDENTIFIER = 200;

export const MAX_PRICE_INTEGER_DIGITS = 8;
export const MAX_PRICE_DECIMAL_PLACES = 6;

export const HARNESS_OPTIONS: { value: ModelHarness; label: string }[] = [
  { value: 'claude', label: 'CLI Claude + Plataforma' },
  { value: 'litellm', label: 'Exclusivo da Plataforma (API)' },
];

export const INSTRUCTOR_MODE_OPTIONS: { value: InstructorMode; label: string }[] = [
  { value: 'auto', label: 'Automático (recomendado por provedor)' },
  { value: 'tools', label: 'Chamada de ferramentas (Tools)' },
  { value: 'json', label: 'Objeto JSON' },
  { value: 'md_json', label: 'JSON em bloco Markdown' },
];

export interface ModelForm {
  title: string;
  identifier: string;
  harness: ModelHarness;
  instructorMode: InstructorMode;
  /** Id of the provider profile, or '' for the CLI's own login (claude only). */
  providerProfileId: string;
  /** USD per million tokens as typed; '' when empty. */
  inputPrice: string;
  outputPrice: string;
}

export interface ModelFormErrors {
  title?: string;
  identifier?: string;
  providerProfile?: string;
  prices?: string;
  general?: string;
}

export function compatibleProfiles(profiles: ProviderProfile[], harness: ModelHarness): ProviderProfile[] {
  if (harness === 'claude') return profiles.filter((p) => (p.provider ?? 'anthropic') === 'anthropic');
  return profiles;
}

export function providerProfileError(harness: ModelHarness, providerProfileId: string): string | null {
  if (harness === 'litellm' && !providerProfileId) return 'Selecione um perfil de provedor.';
  return null;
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

/** A decimal price as the API sends it ("3.500000") without the zeros that carry no information ("3.5"). */
export function formatPrice(price: string | null): string {
  if (price === null) return '';
  return price.includes('.') ? price.replace(/0+$/, '').replace(/\.$/, '') : price;
}

/** The initial values of the form for `model`, or an empty one when registering. */
export function initialForm(model: CatalogModel | null): ModelForm {
  return {
    title: model?.title ?? '',
    identifier: model?.identifier ?? '',
    harness: model?.harness ?? 'claude',
    instructorMode: model?.instructor_mode ?? 'auto',
    providerProfileId: model?.provider_profile_id ?? '',
    inputPrice: formatPrice(model?.input_price_per_mtok ?? null),
    outputPrice: formatPrice(model?.output_price_per_mtok ?? null),
  };
}

/** The typed price normalised for the API (trimmed, `,` as the decimal separator accepted). */
function normalizePrice(value: string): string {
  return value.trim().replace(',', '.');
}

/** Both prices come together or not at all; each one is a non-negative decimal with the precision of the API. */
export function pricesError(input: string, output: string): string | null {
  const [a, b] = [normalizePrice(input), normalizePrice(output)];
  if (!a && !b) return null;
  if (!a || !b) return 'Informe os dois preços ou nenhum.';
  for (const value of [a, b]) {
    if (value.startsWith('-')) return 'Os preços não podem ser negativos.';
    const match = /^(\d+)(?:\.(\d+))?$/.exec(value);
    if (!match) return 'Use apenas números nos preços, por exemplo 3.5.';
    if ((match[1] ?? '').replace(/^0+(?=\d)/, '').length > MAX_PRICE_INTEGER_DIGITS) return 'O preço é grande demais.';
    if ((match[2]?.length ?? 0) > MAX_PRICE_DECIMAL_PLACES) {
      return `Use no máximo ${MAX_PRICE_DECIMAL_PLACES} casas decimais nos preços.`;
    }
  }
  return null;
}

/** Same number, whatever the zeros ("3.5" and "3.500000"). */
function samePrice(saved: string | null, typed: string): boolean {
  const normalized = normalizePrice(typed);
  if (saved === null || !normalized) return saved === null && !normalized;
  return Number(saved) === Number(normalized);
}

/** What differs from the saved value, trimmed. An untouched field stays out even if it was imported with stray spaces. */
function changed(saved: string, typed: string): string | undefined {
  const trimmed = typed.trim();
  return typed === saved || trimmed === saved ? undefined : trimmed;
}

/**
 * Body of the PATCH: only the fields that changed, since the API validates every identifier it receives.
 * `harness` is immutable after creation and is never sent. An emptied profile or price pair goes as `null`,
 * which clears it; the prices always go together.
 */
export function modelChanges(model: CatalogModel, form: ModelForm): Omit<Partial<ModelInput>, 'harness'> {
  const title = changed(model.title, form.title);
  const identifier = changed(model.identifier, form.identifier);
  const instructorModeChanged = form.instructorMode !== (model.instructor_mode ?? 'auto');
  const profileChanged = form.providerProfileId !== (model.provider_profile_id ?? '');
  const pricesChanged =
    !samePrice(model.input_price_per_mtok, form.inputPrice) || !samePrice(model.output_price_per_mtok, form.outputPrice);
  return {
    ...(title === undefined ? {} : { title }),
    ...(identifier === undefined ? {} : { identifier }),
    ...(instructorModeChanged ? { instructor_mode: form.instructorMode } : {}),
    ...(profileChanged ? { provider_profile_id: form.providerProfileId || null } : {}),
    ...(pricesChanged ? priceFields(form) : {}),
  };
}

/** Body of the POST: the prices and the profile are left out when empty. */
export function modelCreation(form: ModelForm): ModelInput {
  return {
    title: form.title.trim(),
    identifier: form.identifier.trim(),
    harness: form.harness,
    instructor_mode: form.instructorMode,
    ...(form.providerProfileId ? { provider_profile_id: form.providerProfileId } : {}),
    ...(normalizePrice(form.inputPrice) ? priceFields(form) : {}),
  };
}

function priceFields(form: ModelForm): Pick<ModelInput, 'input_price_per_mtok' | 'output_price_per_mtok'> {
  return {
    input_price_per_mtok: normalizePrice(form.inputPrice) || null,
    output_price_per_mtok: normalizePrice(form.outputPrice) || null,
  };
}

/** "3 agentes em 2 projetos". */
export function usageSummary(usages: CatalogModelUsage[]): string {
  const projects = new Set(usages.map((usage) => usage.project_id)).size;
  return `${usages.length} ${usages.length === 1 ? 'agente' : 'agentes'} em ${projects} ${projects === 1 ? 'projeto' : 'projetos'}`;
}

export function formatStructuredOutputProbe(result: StructuredOutputTestResult): string {
  if (result.ok) {
    return `✔ Extração validada — Modo efetivo: ${result.effective_mode} · Tokens (in / out): ${result.input_tokens} / ${result.output_tokens} · Latência: ${result.latency_ms} ms`;
  }
  return `✖ ${result.error ?? 'Falha na extração estruturada.'} — Modo efetivo: ${result.effective_mode} · Latência: ${result.latency_ms} ms`;
}

export function modelDeleteError(error: unknown): string {
  const code = errorCode(error);
  if (code === 'model_in_use') {
    const usages = errorField<CatalogModelUsage[]>(error, 'usages');
    const usedInSettings = errorField<boolean>(error, 'used_in_settings');
    if (usedInSettings && (!usages || usages.length === 0)) {
      return 'Este modelo passou a ser usado nas Configurações globais. Digite o título para confirmar a exclusão.';
    }
    return 'Este modelo passou a ser usado por agentes. Digite o título para confirmar a exclusão.';
  }
  if (code === 'validation_error') return 'O título digitado não coincide com o título atual do modelo.';
  return errorMessage(error);
}

/** Where to show a failed write. The API answers conflicts with a generic code, so only `detail` names the field. */
export function modelWriteErrors(error: unknown): ModelFormErrors {
  if (errorCode(error) === 'model_used_in_settings') {
    return {
      providerProfile:
        'Este modelo está selecionado como padrão nas Configurações da instância e não pode ficar sem perfil de provedor.',
    };
  }
  const message = errorMessage(error);
  if (message === 'Model title already in use') return { title: 'Já existe um modelo com este título.' };
  if (message === 'Model identifier already in use') return { identifier: 'Já existe um modelo com este identificador.' };
  if (message === 'Model title or identifier already in use') {
    return { general: 'Já existe um modelo com este título ou identificador.' };
  }
  if (error instanceof AxiosError && error.response?.status === 422) {
    // FastAPI's own 422 lists the fields in `detail`; the domain ones (an unknown profile) in `errors`.
    const body = error.response.data as (ApiErrorBody & { errors?: unknown }) | undefined;
    const list = Array.isArray(body?.detail) ? body.detail : Array.isArray(body?.errors) ? body.errors : [];
    const errors: ModelFormErrors = {};
    for (const item of list as { loc?: unknown[]; msg: string }[]) {
      const field = item.loc?.[1];
      if (field === 'title' || field === 'identifier') errors[field] ??= item.msg;
      else if (field === 'provider_profile_id') {
        errors.providerProfile ??=
          message === 'Provider profile not found' || item.msg.toLowerCase().includes('not found')
            ? 'O perfil de provedor não existe mais. Escolha outro.'
            : item.msg;
      } else if (field === 'input_price_per_mtok' || field === 'output_price_per_mtok') errors.prices ??= item.msg;
    }
    if (Object.keys(errors).length) return errors;
  }
  return { general: message };
}
