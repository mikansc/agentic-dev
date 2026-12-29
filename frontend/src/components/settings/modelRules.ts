import { AxiosError } from 'axios';
import { errorCode, errorField, errorMessage, type ApiErrorBody } from '../../services/api';
import type {
  CatalogModel,
  CatalogModelUsage,
  EffortLevel,
  HarnessInfo,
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

/**
 * Built-in fallback harness metadata matching backend `HARNESS_REGISTRY`, used while
 * `GET /api/v1/harnesses` is loading or in unit tests that omit explicit `harnesses`.
 */
export const DEFAULT_HARNESSES: HarnessInfo[] = [
  {
    id: 'claude',
    label: 'CLI Claude + Plataforma',
    description:
      'Compatível com agentes CLI no Runner (perfil Anthropic opcional ou login local) e com chamadas estruturadas da plataforma.',
    kind: 'cli',
    profile_policy: 'optional',
    allowed_providers: ['anthropic'],
    supports_structured_output: true,
    effort_levels: ['low', 'medium', 'high', 'xhigh', 'max'],
  },
  {
    id: 'agy',
    label: 'CLI Antigravity (agy)',
    description: 'Compatível com agentes CLI no Runner usando o login local da ferramenta agy.',
    kind: 'cli',
    profile_policy: 'none',
    allowed_providers: [],
    supports_structured_output: false,
    effort_levels: ['low', 'medium', 'high', 'xhigh', 'max'],
  },
  {
    id: 'codex',
    label: 'CLI Codex (codex)',
    description: 'Compatível com agentes CLI no Runner usando o login local da ferramenta codex.',
    kind: 'cli',
    profile_policy: 'none',
    allowed_providers: [],
    supports_structured_output: false,
    effort_levels: ['none', 'minimal', 'low', 'medium', 'high', 'xhigh'],
  },
  {
    id: 'litellm',
    label: 'Exclusivo da Plataforma (API)',
    description:
      'Exclusivo para chamadas diretas da plataforma; exige perfil de provedor e não aparece nos agentes CLI.',
    kind: 'api',
    profile_policy: 'required',
    allowed_providers: null,
    supports_structured_output: true,
    effort_levels: [],
  },
];

function resolveHarnesses(harnesses?: HarnessInfo[]): HarnessInfo[] {
  return harnesses && harnesses.length > 0 ? harnesses : DEFAULT_HARNESSES;
}

/** Looks up the metadata for `harness` in `harnesses`, falling back to `DEFAULT_HARNESSES`. */
export function getHarnessInfo(harness: ModelHarness | string, harnesses?: HarnessInfo[]): HarnessInfo | undefined {
  return resolveHarnesses(harnesses).find((h) => h.id === harness);
}

/** Builds `<select>` options from `harnesses` (or `DEFAULT_HARNESSES` when omitted/empty). */
export function harnessOptions(harnesses?: HarnessInfo[]): { value: ModelHarness; label: string }[] {
  return resolveHarnesses(harnesses).map((h) => ({ value: h.id, label: h.label }));
}

/** Human-readable harness label from `harnesses`, falling back to the raw harness ID. */
export function harnessLabel(harness: ModelHarness | string, harnesses?: HarnessInfo[]): string {
  return getHarnessInfo(harness, harnesses)?.label ?? harness;
}

export const HARNESS_OPTIONS: { value: ModelHarness; label: string }[] = harnessOptions(DEFAULT_HARNESSES);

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
  /** Levels selected for the model, in the harness registry order (D11). */
  efforts: EffortLevel[];
}

export interface ModelFormErrors {
  title?: string;
  identifier?: string;
  providerProfile?: string;
  prices?: string;
  efforts?: string;
  general?: string;
}

/** Filters `profiles` to those allowed by `harness` according to `harnesses` metadata. */
export function compatibleProfiles(
  profiles: ProviderProfile[],
  harness: ModelHarness,
  harnesses?: HarnessInfo[],
): ProviderProfile[] {
  const info = getHarnessInfo(harness, harnesses);
  if (!info) return profiles;
  if (info.profile_policy === 'none') return [];
  if (info.allowed_providers === null) return profiles;
  const allowed = new Set(info.allowed_providers);
  return profiles.filter((p) => allowed.has(p.provider ?? 'anthropic'));
}

/** Validates `providerProfileId` against the `profile_policy` of `harness`. */
export function providerProfileError(
  harness: ModelHarness,
  providerProfileId: string,
  harnesses?: HarnessInfo[],
): string | null {
  const info = getHarnessInfo(harness, harnesses);
  if (!info) return null;
  if (info.profile_policy === 'required' && !providerProfileId) return 'Selecione um perfil de provedor.';
  if (info.profile_policy === 'none' && providerProfileId) return 'Este harness não aceita perfil de provedor.';
  return null;
}

/** Returns whether `harness` supports platform structured output extraction (`instructor`). */
export function supportsStructuredOutput(harness: ModelHarness, harnesses?: HarnessInfo[]): boolean {
  return getHarnessInfo(harness, harnesses)?.supports_structured_output ?? false;
}

/** Returns whether `harness` runs on a Local Runner CLI (`kind === 'cli'`). */
export function isCliHarness(harness: ModelHarness, harnesses?: HarnessInfo[]): boolean {
  return getHarnessInfo(harness, harnesses)?.kind === 'cli';
}

/** The effort levels declared by `harness`, in the canonical order of the registry. */
export function effortLevels(harness: ModelHarness | string, harnesses?: HarnessInfo[]): EffortLevel[] {
  return getHarnessInfo(harness, harnesses)?.effort_levels ?? [];
}

/** Only a CLI harness with levels declared by the registry accepts effort levels (RF-07, D1). */
export function supportsEfforts(harness: ModelHarness, harnesses?: HarnessInfo[]): boolean {
  return isCliHarness(harness, harnesses) && effortLevels(harness, harnesses).length > 0;
}

/** Display label of an effort level: `none` means the model runs without reasoning (Codex). */
export function effortLabel(level: EffortLevel): string {
  return level === 'none' ? 'none (sem raciocínio)' : level;
}

/** Keeps the selected levels that `harness` accepts, in the registry order. */
export function keepEfforts(
  efforts: readonly EffortLevel[],
  harness: ModelHarness,
  harnesses?: HarnessInfo[],
): EffortLevel[] {
  return effortLevels(harness, harnesses).filter((level) => efforts.includes(level));
}

/** Same set of levels, whatever the order they were selected. */
export function sameEfforts(left: readonly EffortLevel[], right: readonly EffortLevel[]): boolean {
  const a = new Set(left);
  const b = new Set(right);
  return a.size === b.size && [...a].every((level) => b.has(level));
}

/** "low, high, max" in the registry order, or a dash when the model accepts no level. */
export function formatEfforts(
  efforts: readonly EffortLevel[],
  harness?: ModelHarness,
  harnesses?: HarnessInfo[],
): string {
  if (efforts.length === 0) return '—';
  const order = harness ? effortLevels(harness, harnesses) : [];
  const ordered = order.filter((level) => efforts.includes(level));
  return [...ordered, ...efforts.filter((level) => !ordered.includes(level))].join(', ');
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
    efforts: [...(model?.available_efforts ?? [])],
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
  const effortsChanged = !sameEfforts(model.available_efforts ?? [], form.efforts);
  return {
    ...(title === undefined ? {} : { title }),
    ...(identifier === undefined ? {} : { identifier }),
    ...(instructorModeChanged ? { instructor_mode: form.instructorMode } : {}),
    ...(profileChanged ? { provider_profile_id: form.providerProfileId || null } : {}),
    ...(pricesChanged ? priceFields(form) : {}),
    // `[]` clears the list; an unchanged set (even in another order) stays out (D12).
    ...(effortsChanged ? { available_efforts: form.efforts } : {}),
  };
}

/** Body of the POST: the prices, the profile and the efforts are left out when empty. */
export function modelCreation(form: ModelForm, harnesses?: HarnessInfo[]): ModelInput {
  const efforts = keepEfforts(form.efforts, form.harness, harnesses);
  return {
    title: form.title.trim(),
    identifier: form.identifier.trim(),
    harness: form.harness,
    instructor_mode: form.instructorMode,
    ...(form.providerProfileId ? { provider_profile_id: form.providerProfileId } : {}),
    ...(normalizePrice(form.inputPrice) ? priceFields(form) : {}),
    ...(efforts.length ? { available_efforts: efforts } : {}),
  };
}

function priceFields(form: ModelForm): Pick<ModelInput, 'input_price_per_mtok' | 'output_price_per_mtok'> {
  return {
    input_price_per_mtok: normalizePrice(form.inputPrice) || null,
    output_price_per_mtok: normalizePrice(form.outputPrice) || null,
  };
}

/**
 * "3 agentes em 2 projetos", "1 agente global", "2 agentes em 1 projeto e globais". Counts agents, not links:
 * an agent with the model as primary and as fallback counts once.
 */
export function usageSummary(usages: CatalogModelUsage[]): string {
  const agents = new Set(usages.map((usage) => usage.agent_id)).size;
  const hasGlobal = usages.some((usage) => usage.project_id === null);
  const projects = new Set(usages.map((usage) => usage.project_id).filter((id): id is string => id !== null)).size;
  if (projects === 0 && hasGlobal) {
    return `${agents} ${agents === 1 ? 'agente global' : 'agentes globais'}`;
  }
  const base = `${agents} ${agents === 1 ? 'agente' : 'agentes'} em ${projects} ${projects === 1 ? 'projeto' : 'projetos'}`;
  return hasGlobal ? `${base} e globais` : base;
}

/** Which roles the model plays among `usages` (epic f80aaa16, D6). */
function usageRoles(usages: CatalogModelUsage[]): { primary: boolean; fallback: boolean } {
  return {
    primary: usages.some((usage) => usage.role === 'primary'),
    fallback: usages.some((usage) => usage.role === 'fallback'),
  };
}

/** What a confirmed deletion does: primary links go back to the default model, fallback links are cleared. */
export function deleteImpact(usages: CatalogModelUsage[]): string {
  const { primary, fallback } = usageRoles(usages);
  if (primary && fallback) {
    return (
      'quem o usa como modelo principal volta ao modelo padrão, quem o usa como fallback fica sem modelo de ' +
      'fallback, e todos têm a versão incrementada'
    );
  }
  if (fallback) return 'eles ficam sem modelo de fallback e têm a versão incrementada';
  return 'eles voltam ao modelo padrão e têm a versão incrementada';
}

/**
 * What a new identifier (or provider profile, when `identifier` is null) does to the agents: primary links use it in
 * the next runs, fallback links only when the fallback is triggered.
 */
export function changeImpact(usages: CatalogModelUsage[], identifier: string | null): string {
  const { primary, fallback } = usageRoles(usages);
  const effect = (verb: string) =>
    identifier === null
      ? `${verb} a executar com o novo perfil de provedor`
      : `${verb} a usar o identificador ${identifier}`;
  if (primary && fallback) {
    return (
      `Quem usa este modelo como modelo principal ${effect('passa')} nas próximas execuções, ` +
      `quem o usa como fallback ${effect('passa')} quando o fallback for acionado, e todos têm a versão incrementada.`
    );
  }
  if (fallback) {
    return (
      `Os agentes que usam este modelo como modelo de fallback ${effect('passam')} quando o fallback for acionado ` +
      'e têm a versão incrementada.'
    );
  }
  return (
    `Os agentes que usam este modelo como modelo principal ${effect('passam')} nas próximas execuções ` +
    'e têm a versão incrementada.'
  );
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
  if (message === 'Model identifier already in use') return { identifier: 'Já existe um modelo deste tipo de execução com este identificador.' };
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
      else if (field === 'available_efforts') {
        errors.efforts ??=
          message === 'This harness does not support effort levels' || item.msg.includes('does not accept effort levels')
            ? 'Este harness não aceita níveis de esforço.'
            : item.msg.startsWith('unsupported effort level:')
              ? `Nível de esforço inválido: ${item.msg.slice('unsupported effort level:'.length).trim()}.`
              : item.msg;
      }
    }
    if (Object.keys(errors).length) return errors;
  }
  return { general: message };
}
