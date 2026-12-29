import { AxiosError, AxiosHeaders } from 'axios';
import { makeHarness, makeModel, makeModelUsage, makeProviderProfile } from '../../test/factories';
import type { EffortLevel, HarnessInfo } from '../../types/api';
import {
  DEFAULT_HARNESSES,
  HARNESS_OPTIONS,
  INSTRUCTOR_MODE_OPTIONS,
  compatibleProfiles,
  effortLabel,
  effortLevels,
  formatEfforts,
  formatPrice,
  formatStructuredOutputProbe,
  getHarnessInfo,
  harnessLabel,
  harnessOptions,
  identifierError,
  initialForm,
  isCliHarness,
  keepEfforts,
  modelChanges,
  modelCreation,
  modelDeleteError,
  modelWriteErrors,
  pricesError,
  providerProfileError,
  sameEfforts,
  supportsEfforts,
  supportsStructuredOutput,
  titleError,
  changeImpact,
  deleteImpact,
  usageSummary,
  type ModelForm,
} from './modelRules';

const form = (overrides: Partial<ModelForm> = {}): ModelForm => ({
  title: 'Sonnet',
  identifier: 'claude-sonnet-5',
  harness: 'claude',
  instructorMode: 'auto',
  providerProfileId: '',
  inputPrice: '',
  outputPrice: '',
  efforts: [],
  ...overrides,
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

describe('titleError', () => {
  it('requires a title of at most 200 characters, ignoring the spaces around it', () => {
    expect(titleError('   ')).toBe('Informe o título.');
    expect(titleError('a'.repeat(201))).toBe('Use no máximo 200 caracteres.');
    expect(titleError(` ${'a'.repeat(200)} `)).toBeNull();
  });
});

describe('identifierError', () => {
  it.each([
    ['  ', 'Informe o identificador.'],
    ['a'.repeat(201), 'Use no máximo 200 caracteres.'],
    ['claude sonnet', 'Não use espaços nem caracteres de controle.'],
    ['claude\tsonnet', 'Não use espaços nem caracteres de controle.'],
    ['claude\u0000sonnet', 'Não use espaços nem caracteres de controle.'],
    ['claude sonnet', 'Não use espaços nem caracteres de controle.'],
    ['--dangerous', 'Não comece com "-".'],
  ])('rejects %j', (value, message) => {
    expect(identifierError(value)).toBe(message);
  });

  it('accepts a free-text identifier of another provider, such as openai/gpt-5', () => {
    expect(identifierError('openai/gpt-5')).toBeNull();
    expect(identifierError('anthropic/claude-sonnet-4.5:thinking')).toBeNull();
  });

  it('accepts a valid identifier with spaces around it', () => {
    expect(identifierError(' claude-sonnet-5 ')).toBeNull();
    expect(identifierError('claude-sonnet-5[1m]')).toBeNull();
  });
});

describe('modelChanges', () => {
  const model = makeModel({ title: 'Sonnet', identifier: 'claude-sonnet-5' });

  it('sends only the fields that changed, trimmed', () => {
    expect(modelChanges(model, form({ title: ' Rápido ', identifier: 'claude-sonnet-5' }))).toEqual({ title: 'Rápido' });
    expect(modelChanges(model, form({ title: 'Sonnet', identifier: 'claude-opus-5' }))).toEqual({ identifier: 'claude-opus-5' });
    expect(modelChanges(model, form({ title: 'Rápido', identifier: 'x' }))).toEqual({ title: 'Rápido', identifier: 'x' });
  });

  it('sends nothing when only the spaces around a value changed', () => {
    expect(modelChanges(model, form({ title: 'Sonnet ', identifier: ' claude-sonnet-5' }))).toEqual({});
  });

  it('leaves out an untouched identifier imported with stray spaces', () => {
    const imported = makeModel({ identifier: ' sonnet legado ' });
    expect(modelChanges(imported, form({ title: 'Novo', identifier: ' sonnet legado ' }))).toEqual({ title: 'Novo' });
  });
});

describe('usageSummary', () => {
  it('counts an agent linked as primary and as fallback once', () => {
    expect(
      usageSummary([makeModelUsage({ agent_id: 'a1' }), makeModelUsage({ agent_id: 'a1', role: 'fallback' })]),
    ).toBe('1 agente em 1 projeto');
  });

  it('counts the agents and the distinct projects, with the right plural', () => {
    expect(usageSummary([makeModelUsage()])).toBe('1 agente em 1 projeto');
    expect(usageSummary([makeModelUsage(), makeModelUsage({ agent_id: 'a2' })])).toBe('2 agentes em 1 projeto');
    expect(
      usageSummary([
        makeModelUsage(),
        makeModelUsage({ agent_id: 'a2' }),
        makeModelUsage({ agent_id: 'a3', project_id: 'p2' }),
      ]),
    ).toBe('3 agentes em 2 projetos');
  });

  it('counts global agents alone or mixed with project-scoped agents', () => {
    expect(usageSummary([makeModelUsage({ project_id: null, project_name: null })])).toBe('1 agente global');
    expect(
      usageSummary([
        makeModelUsage({ project_id: null, project_name: null, agent_id: 'g1' }),
        makeModelUsage({ project_id: null, project_name: null, agent_id: 'g2' }),
      ]),
    ).toBe('2 agentes globais');
    expect(
      usageSummary([
        makeModelUsage({ project_id: null, project_name: null, agent_id: 'g1' }),
        makeModelUsage({ project_id: 'p1', project_name: 'Alpha', agent_id: 'a1' }),
      ]),
    ).toBe('2 agentes em 1 projeto e globais');
    expect(
      usageSummary([
        makeModelUsage({ project_id: null, project_name: null, agent_id: 'g1' }),
        makeModelUsage({ project_id: 'p1', project_name: 'Alpha', agent_id: 'a1' }),
        makeModelUsage({ project_id: 'p2', project_name: 'Beta', agent_id: 'a2' }),
      ]),
    ).toBe('3 agentes em 2 projetos e globais');
  });
});

describe('modelWriteErrors', () => {
  it('puts the conflicts of the API on their fields, in Portuguese', () => {
    expect(modelWriteErrors(apiError(409, { detail: 'Model title already in use', code: 'conflict' }))).toEqual({
      title: 'Já existe um modelo com este título.',
    });
    expect(modelWriteErrors(apiError(409, { detail: 'Model identifier already in use', code: 'conflict' }))).toEqual({
      identifier: 'Já existe um modelo deste tipo de execução com este identificador.',
    });
  });

  it('keeps the conflict that does not name a field as a general error', () => {
    expect(modelWriteErrors(apiError(409, { detail: 'Model title or identifier already in use' }))).toEqual({
      general: 'Já existe um modelo com este título ou identificador.',
    });
  });

  it('reads the field of a 422 from its loc', () => {
    const error = apiError(422, { detail: [{ loc: ['body', 'identifier'], msg: 'must not start with -' }] });
    expect(modelWriteErrors(error)).toEqual({ identifier: 'must not start with -' });
  });

  it('falls back to the general error for anything else', () => {
    expect(modelWriteErrors(apiError(500, { detail: 'boom' }))).toEqual({ general: 'boom' });
    expect(modelWriteErrors(apiError(422, { detail: [{ loc: ['body'], msg: 'bad body' }] }))).toEqual({ general: 'bad body' });
  });
});

describe('pricesError', () => {
  it('accepts both prices empty or both filled, with a dot or a comma', () => {
    expect(pricesError('', '')).toBeNull();
    expect(pricesError(' ', '')).toBeNull();
    expect(pricesError('3', '15')).toBeNull();
    expect(pricesError('0', '0.000001')).toBeNull();
    expect(pricesError('2,5', '99999999.999999')).toBeNull();
  });

  it.each([
    ['3', '', 'Informe os dois preços ou nenhum.'],
    ['', '3', 'Informe os dois preços ou nenhum.'],
    ['-1', '3', 'Os preços não podem ser negativos.'],
    ['3', '-0.5', 'Os preços não podem ser negativos.'],
    ['abc', '3', 'Use apenas números nos preços, por exemplo 3.5.'],
    ['1e3', '3', 'Use apenas números nos preços, por exemplo 3.5.'],
    ['1.1234567', '3', 'Use no máximo 6 casas decimais nos preços.'],
    ['100000000', '3', 'O preço é grande demais.'],
  ])('rejects %j / %j', (input, output, message) => {
    expect(pricesError(input, output)).toBe(message);
  });
});

describe('formatPrice', () => {
  it('drops the zeros that carry no information', () => {
    expect(formatPrice(null)).toBe('');
    expect(formatPrice('3.500000')).toBe('3.5');
    expect(formatPrice('15.000000')).toBe('15');
    expect(formatPrice('0.000001')).toBe('0.000001');
    expect(formatPrice('0')).toBe('0');
    expect(formatPrice('10')).toBe('10');
  });
});

describe('profile and prices in the form payloads', () => {
  const linked = makeModel({
    provider_profile_id: 'pp1',
    provider_profile_name: 'GLM',
    input_price_per_mtok: '3.500000',
    output_price_per_mtok: '15.000000',
  });

  it('starts the form from the saved profile and prices', () => {
    expect(initialForm(linked)).toEqual(form({ providerProfileId: 'pp1', inputPrice: '3.5', outputPrice: '15' }));
    expect(initialForm(null)).toEqual(form({ title: '', identifier: '' }));
  });

  it('leaves profile and prices out of a creation that has none', () => {
    expect(modelCreation(form({ title: ' A ', identifier: ' b ' }))).toEqual({
      title: 'A',
      identifier: 'b',
      harness: 'claude',
      instructor_mode: 'auto',
    });
  });

  it('sends profile and both prices on creation', () => {
    expect(modelCreation(form({ providerProfileId: 'pp1', inputPrice: '3,5', outputPrice: '15' }))).toEqual({
      title: 'Sonnet',
      identifier: 'claude-sonnet-5',
      harness: 'claude',
      instructor_mode: 'auto',
      provider_profile_id: 'pp1',
      input_price_per_mtok: '3.5',
      output_price_per_mtok: '15',
    });
  });

  it('sends nothing for a profile and prices left as saved, whatever the zeros', () => {
    expect(modelChanges(linked, initialForm(linked))).toEqual({});
    expect(modelChanges(linked, { ...initialForm(linked), inputPrice: '3.50' })).toEqual({});
  });

  it('sends both prices when one changes, and the profile alone when only it changes', () => {
    expect(modelChanges(linked, { ...initialForm(linked), outputPrice: '20' })).toEqual({
      input_price_per_mtok: '3.5',
      output_price_per_mtok: '20',
    });
    expect(modelChanges(linked, { ...initialForm(linked), providerProfileId: 'pp2' })).toEqual({ provider_profile_id: 'pp2' });
  });

  it('clears the profile and the prices with null', () => {
    expect(modelChanges(linked, form({ title: linked.title, identifier: linked.identifier }))).toEqual({
      provider_profile_id: null,
      input_price_per_mtok: null,
      output_price_per_mtok: null,
    });
  });

  it('reads the profile and price fields of a 422, from detail or from errors', () => {
    expect(
      modelWriteErrors(apiError(422, { detail: 'Provider profile not found', errors: [{ loc: ['body', 'provider_profile_id'], msg: 'x' }] })),
    ).toEqual({ providerProfile: 'O perfil de provedor não existe mais. Escolha outro.' });
    expect(modelWriteErrors(apiError(422, { detail: [{ loc: ['body', 'input_price_per_mtok'], msg: 'too low' }] }))).toEqual({
      prices: 'too low',
    });
  });
});

describe('effort levels', () => {
  it('reads the levels from the registry and only lets a CLI with declared levels accept them', () => {
    expect(effortLevels('claude')).toEqual(['low', 'medium', 'high', 'xhigh', 'max']);
    expect(effortLevels('litellm')).toEqual([]);
    expect(supportsEfforts('claude')).toBe(true);
    expect(supportsEfforts('agy')).toBe(true);
    expect(supportsEfforts('litellm')).toBe(false);

    const limited = makeHarness({ id: 'agy', effort_levels: ['high'] });
    expect(effortLevels('agy', [limited])).toEqual(['high']);
    expect(supportsEfforts('agy', [makeHarness({ id: 'agy', effort_levels: [] })])).toBe(false);
    expect(supportsEfforts('litellm', [makeHarness({ id: 'litellm', kind: 'api', effort_levels: ['low'] })])).toBe(
      false,
    );
  });

  it('keeps only the accepted levels in registry order and compares them as a set', () => {
    expect(keepEfforts(['max', 'low'], 'claude')).toEqual(['low', 'max']);
    expect(keepEfforts(['max', 'low'], 'agy', [makeHarness({ id: 'agy', effort_levels: ['low'] })])).toEqual(['low']);
    expect(keepEfforts(['low'], 'litellm')).toEqual([]);

    expect(sameEfforts(['low', 'high'], ['high', 'low'])).toBe(true);
    expect(sameEfforts(['low'], ['low', 'high'])).toBe(false);
    expect(sameEfforts([], [])).toBe(true);
  });

  it('formats the raw values in registry order or a dash', () => {
    expect(formatEfforts(['max', 'low'], 'claude')).toBe('low, max');
    expect(formatEfforts(['high', 'low'], 'agy')).toBe('low, high');
    expect(formatEfforts([], 'claude')).toBe('—');
    expect(formatEfforts(['low', 'high'])).toBe('low, high');
  });

  it('starts the form from the saved levels', () => {
    const model = makeModel({ available_efforts: ['high', 'low'] });
    expect(initialForm(model)).toEqual(form({ efforts: ['high', 'low'] }));
  });

  it('sends the changed list on PATCH, including an empty one to clear it', () => {
    const model = makeModel({ available_efforts: ['low', 'high'] });
    expect(modelChanges(model, initialForm(model))).toEqual({});
    expect(modelChanges(model, form({ efforts: ['high', 'low'] }))).toEqual({});
    expect(modelChanges(model, form({ efforts: ['low'] }))).toEqual({ available_efforts: ['low'] });
    expect(modelChanges(model, form({ efforts: [] }))).toEqual({ available_efforts: [] });
    expect(modelChanges(model, form({ efforts: ['low', 'high', 'max'] }))).toEqual({
      available_efforts: ['low', 'high', 'max'],
    });
  });

  it('leaves empty levels out of a creation and sends the selection in registry order', () => {
    expect(modelCreation(form())).not.toHaveProperty('available_efforts');
    expect(modelCreation(form({ efforts: ['max', 'low'] })).available_efforts).toEqual(['low', 'max']);
    expect(modelCreation(form({ harness: 'litellm', efforts: ['low'] }))).not.toHaveProperty('available_efforts');
  });

  it('maps a 422 on available_efforts to the efforts field', () => {
    expect(
      modelWriteErrors(
        apiError(422, {
          detail: 'Unsupported effort level',
          errors: [{ loc: ['body', 'available_efforts'], msg: 'unsupported effort level: ultra' }],
        }),
      ),
    ).toEqual({ efforts: 'Nível de esforço inválido: ultra.' });

    expect(
      modelWriteErrors(
        apiError(422, {
          detail: 'This harness does not support effort levels',
          errors: [{ loc: ['body', 'available_efforts'], msg: 'this harness does not accept effort levels' }],
        }),
      ),
    ).toEqual({ efforts: 'Este harness não aceita níveis de esforço.' });
  });
});

describe('harness, instructor_mode, settings conflicts and probe formatting', () => {
  it('exposes contract options for harness and instructor_mode', () => {
    expect(HARNESS_OPTIONS).toEqual([
      { value: 'claude', label: 'CLI Claude + Plataforma' },
      { value: 'agy', label: 'CLI Antigravity (agy)' },
      { value: 'codex', label: 'CLI Codex (codex)' },
      { value: 'litellm', label: 'Exclusivo da Plataforma (API)' },
    ]);
    expect(INSTRUCTOR_MODE_OPTIONS).toEqual([
      { value: 'auto', label: 'Automático (recomendado por provedor)' },
      { value: 'tools', label: 'Chamada de ferramentas (Tools)' },
      { value: 'json', label: 'Objeto JSON' },
      { value: 'md_json', label: 'JSON em bloco Markdown' },
    ]);
  });

  it('filters profiles and validates profile policy across claude, agy and litellm', () => {
    const anthropicLegacy = makeProviderProfile({ id: 'p1', provider: undefined });
    const anthropicExplicit = makeProviderProfile({ id: 'p2', provider: 'anthropic' });
    const gemini = makeProviderProfile({ id: 'p3', provider: 'gemini', name: 'Gemini Cloud' });
    const list = [anthropicLegacy, anthropicExplicit, gemini];

    expect(compatibleProfiles(list, 'claude')).toEqual([anthropicLegacy, anthropicExplicit]);
    expect(compatibleProfiles(list, 'agy')).toEqual([]);
    expect(compatibleProfiles(list, 'litellm')).toEqual(list);

    expect(providerProfileError('claude', '')).toBeNull();
    expect(providerProfileError('agy', '')).toBeNull();
    expect(providerProfileError('agy', 'p1')).toBe('Este harness não aceita perfil de provedor.');
    expect(providerProfileError('litellm', '')).toBe('Selecione um perfil de provedor.');
    expect(providerProfileError('litellm', 'p3')).toBeNull();

    expect(supportsStructuredOutput('claude')).toBe(true);
    expect(supportsStructuredOutput('agy')).toBe(false);
    expect(supportsStructuredOutput('litellm')).toBe(true);

    expect(isCliHarness('claude')).toBe(true);
    expect(isCliHarness('agy')).toBe(true);
    expect(isCliHarness('litellm')).toBe(false);
  });

  it('declares effort levels matching the backend registry and reads them from HarnessInfo[]', () => {
    const canonical: EffortLevel[] = ['low', 'medium', 'high', 'xhigh', 'max'];
    expect(getHarnessInfo('claude')?.effort_levels).toEqual(canonical);
    expect(getHarnessInfo('agy')?.effort_levels).toEqual(canonical);
    expect(getHarnessInfo('litellm')?.effort_levels).toEqual([]);
    for (const harness of DEFAULT_HARNESSES) {
      expect(new Set(harness.effort_levels).size).toBe(harness.effort_levels.length);
    }

    const custom = makeHarness({ id: 'agy', effort_levels: ['high'] });
    expect(getHarnessInfo('agy', [custom])?.effort_levels).toEqual(['high']);
  });

  it('derives options, labels, compatible profiles and capabilities dynamically from HarnessInfo[]', () => {
    const customHarnesses: HarnessInfo[] = [
      {
        ...DEFAULT_HARNESSES[1]!,
        label: 'Agy Customizado',
        profile_policy: 'optional',
        allowed_providers: ['gemini'],
        supports_structured_output: true,
      },
      {
        ...DEFAULT_HARNESSES[3]!,
        kind: 'cli',
      },
    ];
    const anthropic = makeProviderProfile({ id: 'p1', provider: 'anthropic' });
    const gemini = makeProviderProfile({ id: 'p2', provider: 'gemini' });

    expect(harnessOptions(customHarnesses)).toEqual([
      { value: 'agy', label: 'Agy Customizado' },
      { value: 'litellm', label: 'Exclusivo da Plataforma (API)' },
    ]);
    expect(harnessLabel('agy', customHarnesses)).toBe('Agy Customizado');
    expect(getHarnessInfo('agy', customHarnesses)?.label).toBe('Agy Customizado');
    expect(compatibleProfiles([anthropic, gemini], 'agy', customHarnesses)).toEqual([gemini]);
    expect(supportsStructuredOutput('agy', customHarnesses)).toBe(true);
    expect(isCliHarness('litellm', customHarnesses)).toBe(true);
  });

  it('sends instructor_mode changes and never sends harness on PATCH', () => {
    const saved = makeModel({ harness: 'litellm', instructor_mode: 'auto', provider_profile_id: 'p3' });
    expect(modelChanges(saved, { ...initialForm(saved), harness: 'claude', instructorMode: 'json' })).toEqual({
      instructor_mode: 'json',
    });
    expect(modelChanges(saved, initialForm(saved))).toEqual({});
  });

  it('maps 409 model_used_in_settings on write and delete', () => {
    expect(
      modelWriteErrors(
        apiError(409, {
          detail: 'Model is selected in settings',
          code: 'model_used_in_settings',
        }),
      ),
    ).toEqual({
      providerProfile:
        'Este modelo está selecionado como padrão nas Configurações da instância e não pode ficar sem perfil de provedor.',
    });

    expect(
      modelDeleteError(
        apiError(409, {
          detail: 'Model in use',
          code: 'model_in_use',
          usages: [],
          used_in_settings: true,
        }),
      ),
    ).toBe('Este modelo passou a ser usado nas Configurações globais. Digite o título para confirmar a exclusão.');
  });

  it('formats structured output probe results for success and failure', () => {
    expect(
      formatStructuredOutputProbe({
        ok: true,
        provider: 'gemini',
        model_identifier: 'gemini-2.5-flash',
        effective_mode: 'json',
        latency_ms: 482,
        input_tokens: 94,
        output_tokens: 18,
        error: null,
      }),
    ).toBe('✔ Extração validada — Modo efetivo: json · Tokens (in / out): 94 / 18 · Latência: 482 ms');

    expect(
      formatStructuredOutputProbe({
        ok: false,
        provider: 'gemini',
        model_identifier: 'gemini-2.5-flash',
        effective_mode: 'tools',
        latency_ms: 310,
        input_tokens: 0,
        output_tokens: 0,
        error: 'Invalid API key',
      }),
    ).toBe('✖ Invalid API key — Modo efetivo: tools · Latência: 310 ms');
  });
});

describe('deleteImpact and changeImpact', () => {
  const primary = makeModelUsage({ agent_id: 'a1', role: 'primary' });
  const fallback = makeModelUsage({ agent_id: 'a2', role: 'fallback' });

  it('says primary agents go back to the default model', () => {
    expect(deleteImpact([primary])).toBe('eles voltam ao modelo padrão e têm a versão incrementada');
    expect(changeImpact([primary], 'claude-sonnet-5')).toBe(
      'Os agentes que usam este modelo como modelo principal passam a usar o identificador claude-sonnet-5 ' +
        'nas próximas execuções e têm a versão incrementada.',
    );
  });

  it('says fallback agents lose their fallback, never that they go back to the default model', () => {
    expect(deleteImpact([fallback])).toBe('eles ficam sem modelo de fallback e têm a versão incrementada');
    expect(changeImpact([fallback], 'claude-sonnet-5')).toBe(
      'Os agentes que usam este modelo como modelo de fallback passam a usar o identificador claude-sonnet-5 ' +
        'quando o fallback for acionado e têm a versão incrementada.',
    );
    expect(changeImpact([fallback], null)).toBe(
      'Os agentes que usam este modelo como modelo de fallback passam a executar com o novo perfil de provedor ' +
        'quando o fallback for acionado e têm a versão incrementada.',
    );
  });

  it('describes both effects when the model plays both roles', () => {
    expect(deleteImpact([primary, fallback])).toBe(
      'quem o usa como modelo principal volta ao modelo padrão, quem o usa como fallback fica sem modelo de fallback, ' +
        'e todos têm a versão incrementada',
    );
    expect(changeImpact([fallback, primary], 'claude-sonnet-5')).toBe(
      'Quem usa este modelo como modelo principal passa a usar o identificador claude-sonnet-5 nas próximas execuções, ' +
        'quem o usa como fallback passa a usar o identificador claude-sonnet-5 quando o fallback for acionado, ' +
        'e todos têm a versão incrementada.',
    );
  });
});

describe('Codex harness in the catalog rules', () => {
  const CODEX_LEVELS: EffortLevel[] = ['none', 'minimal', 'low', 'medium', 'high', 'xhigh'];

  it('declares the Codex scale, without profile or structured extraction, and leaves Claude and agy unchanged', () => {
    expect(effortLevels('codex')).toEqual(CODEX_LEVELS);
    expect(effortLevels('claude')).toEqual(['low', 'medium', 'high', 'xhigh', 'max']);
    expect(effortLevels('agy')).toEqual(['low', 'medium', 'high', 'xhigh', 'max']);
    expect(supportsEfforts('codex')).toBe(true);
    expect(supportsStructuredOutput('codex')).toBe(false);
    expect(isCliHarness('codex')).toBe(true);
    expect(compatibleProfiles([makeProviderProfile({ provider: 'anthropic' })], 'codex')).toEqual([]);
    expect(providerProfileError('codex', 'pp1')).toBe('Este harness não aceita perfil de provedor.');
  });

  it('keeps only Codex levels and orders them by the registry; max is dropped', () => {
    expect(keepEfforts(['xhigh', 'max', 'none', 'minimal'], 'codex')).toEqual(['none', 'minimal', 'xhigh']);
    expect(keepEfforts(['none', 'minimal', 'low'], 'claude')).toEqual(['low']);
    expect(formatEfforts(['high', 'none', 'minimal'], 'codex')).toBe('none, minimal, high');
  });

  it('labels none as "none (sem raciocínio)" and leaves the other levels as they are', () => {
    expect(effortLabel('none')).toBe('none (sem raciocínio)');
    expect(effortLabel('minimal')).toBe('minimal');
    expect(effortLabel('xhigh')).toBe('xhigh');
  });

  it('explains an identifier conflict as per execution type', () => {
    const error = new AxiosError('Request failed', 'ERR_BAD_REQUEST', undefined, undefined, {
      status: 409,
      statusText: '',
      data: { detail: 'Model identifier already in use', code: 'conflict' },
      headers: new AxiosHeaders(),
      config: { headers: new AxiosHeaders() },
    });
    expect(modelWriteErrors(error)).toEqual({
      identifier: 'Já existe um modelo deste tipo de execução com este identificador.',
    });
  });
});
