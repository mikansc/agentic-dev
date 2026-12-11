import { AxiosError, AxiosHeaders } from 'axios';
import { describe, expect, it } from 'vitest';
import { makeProviderProfile } from '../../test/factories';
import type { ProviderKind } from '../../types/api';
import {
  PROVIDER_OPTIONS,
  profileChanges,
  profileCreateBody,
  profileInUseModels,
  profileNameError,
  profileTokenError,
  profileUrlError,
  profileWriteErrors,
  providerLabel,
  requiresBaseUrl,
} from './providerRules';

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

describe('provider options and helpers', () => {
  it('lists the 7 providers in the contract order with Portuguese labels', () => {
    expect(PROVIDER_OPTIONS).toEqual([
      { value: 'anthropic', label: 'Anthropic' },
      { value: 'openai', label: 'OpenAI' },
      { value: 'gemini', label: 'Gemini' },
      { value: 'deepseek', label: 'DeepSeek' },
      { value: 'openrouter', label: 'OpenRouter' },
      { value: 'ollama', label: 'Ollama' },
      { value: 'openai_compatible', label: 'OpenAI Compatível (Custom)' },
    ]);
    expect(providerLabel()).toBe('Anthropic');
    expect(providerLabel('gemini')).toBe('Gemini');
    expect(providerLabel('openai_compatible')).toBe('OpenAI Compatível (Custom)');
  });

  it('requires base_url only for ollama and openai_compatible', () => {
    const cloud: ProviderKind[] = ['anthropic', 'openai', 'gemini', 'deepseek', 'openrouter'];
    for (const p of cloud) expect(requiresBaseUrl(p)).toBe(false);
    expect(requiresBaseUrl('ollama')).toBe(true);
    expect(requiresBaseUrl('openai_compatible')).toBe(true);
  });
});

describe('profileUrlError', () => {
  it.each(['https://api.z.ai/api/anthropic', 'http://localhost:8080', 'HTTPS://Example.com/v1', '  https://a.io  '])(
    'accepts %s',
    (url) => expect(profileUrlError(url)).toBeNull(),
  );

  it.each(['anthropic', 'openai', 'gemini', 'deepseek', 'openrouter'] as const)(
    'accepts an empty URL for cloud provider %s',
    (provider) => {
      expect(profileUrlError('', provider)).toBeNull();
      expect(profileUrlError('   ', provider)).toBeNull();
    },
  );

  it('accepts an empty URL when provider defaults to anthropic', () => {
    expect(profileUrlError('')).toBeNull();
  });

  it.each(['ollama', 'openai_compatible'] as const)(
    'requires a base URL for %s',
    (provider) => {
      expect(profileUrlError('', provider)).toBe('Informe a URL base.');
      expect(profileUrlError('   ', provider)).toBe('Informe a URL base.');
    },
  );

  it.each([
    ['api.z.ai', 'Comece com http:// ou https://.'],
    ['ftp://a.io', 'Comece com http:// ou https://.'],
    ['https://a io', 'Não use espaços nem caracteres de controle.'],
    ['https://', 'Informe uma URL válida.'],
    ['https://user:pw@a.io', 'Não inclua credenciais na URL.'],
    ['https://user@a.io', 'Não inclua credenciais na URL.'],
    ['https://a.io:99999', 'Informe uma URL válida.'],
    [`https://a.io/${'x'.repeat(500)}`, 'Use no máximo 500 caracteres.'],
  ])('refuses %j', (url, message) => {
    expect(profileUrlError(url, 'anthropic')).toBe(message);
    expect(profileUrlError(url, 'ollama')).toBe(message);
  });
});

describe('name and token rules', () => {
  it('requires a name of at most 200 characters', () => {
    expect(profileNameError('  ')).toBe('Informe o nome.');
    expect(profileNameError('x'.repeat(201))).toBe('Use no máximo 200 caracteres.');
    expect(profileNameError('GLM')).toBeNull();
  });

  it('requires a token on creation only', () => {
    expect(profileTokenError('', true)).toBe('Informe o token.');
    expect(profileTokenError('  ', true)).toBe('Informe o token.');
    expect(profileTokenError('', false)).toBeNull();
    expect(profileTokenError('x'.repeat(501), false)).toBe('Use no máximo 500 caracteres.');
  });
});

describe('request bodies', () => {
  const profile = makeProviderProfile({ name: 'GLM', provider: 'anthropic', base_url: 'https://a.io' });

  it('trims the creation body and normalizes blank base_url to null', () => {
    expect(profileCreateBody({ name: ' GLM ', provider: 'anthropic', base_url: ' https://a.io ', token: ' sk ' })).toEqual({
      name: 'GLM',
      provider: 'anthropic',
      base_url: 'https://a.io',
      token: 'sk',
    });
    expect(profileCreateBody({ name: ' Gemini Cloud ', provider: 'gemini', base_url: '   ', token: ' AIza ' })).toEqual({
      name: 'Gemini Cloud',
      provider: 'gemini',
      base_url: null,
      token: 'AIza',
    });
  });

  it('leaves unchanged fields and empty token out of an edit, normalizing cleared base_url to null', () => {
    expect(profileChanges(profile, { name: 'GLM 2', provider: 'anthropic', base_url: 'https://a.io', token: '' })).toEqual({
      name: 'GLM 2',
    });
    expect(profileChanges(profile, { name: 'GLM', provider: 'anthropic', base_url: 'https://b.io', token: '   ' })).toEqual({
      base_url: 'https://b.io',
    });
    expect(profileChanges(profile, { name: 'GLM', provider: 'anthropic', base_url: '   ', token: '' })).toEqual({
      base_url: null,
    });
    expect(profileChanges(profile, { name: 'GLM', provider: 'openai', base_url: 'https://a.io', token: '' })).toEqual({
      provider: 'openai',
    });
    expect(profileChanges(profile, { name: 'GLM', provider: 'anthropic', base_url: 'https://a.io', token: '' })).toEqual({});
  });

  it('treats missing saved provider as anthropic and null saved base_url as empty', () => {
    const cloudDefault = makeProviderProfile({ name: 'Anthropic Oficial', provider: undefined, base_url: null });
    expect(profileChanges(cloudDefault, { name: 'Anthropic Oficial', provider: 'anthropic', base_url: '  ', token: '' })).toEqual({});
  });

  it('sends the token once it is filled', () => {
    expect(profileChanges(profile, { name: 'GLM', provider: 'anthropic', base_url: 'https://a.io', token: ' new ' })).toEqual({
      token: 'new',
    });
  });
});

describe('API errors', () => {
  it('reads the models of a 409 on delete', () => {
    const models = [{ id: 'm1', title: 'GLM 4.6', identifier: 'glm-4.6' }];
    expect(profileInUseModels(apiError(409, { code: 'provider_profile_in_use', models }))).toEqual(models);
    expect(profileInUseModels(apiError(409, { code: 'conflict' }))).toEqual([]);
    expect(profileInUseModels(new Error('x'))).toEqual([]);
  });

  it('places a 422 on its field and a duplicate-name 409 on the name', () => {
    expect(
      profileWriteErrors(apiError(422, { detail: [{ loc: ['body', 'base_url'], msg: 'must have a host', type: 'x' }] })),
    ).toEqual({ base_url: 'must have a host' });
    expect(profileWriteErrors(apiError(409, { detail: 'Provider profile name already in use' }))).toEqual({
      name: 'Já existe um perfil com este nome.',
    });
    expect(profileWriteErrors(new Error('offline'))).toEqual({ general: 'offline' });
  });

  it('explains a 409 provider_profile_claude_models error in general listing linked models', () => {
    const err = apiError(409, {
      code: 'provider_profile_claude_models',
      detail: 'Provider profile has claude models',
      models: [
        { id: 'm1', title: 'Sonnet', identifier: 'claude-sonnet-5' },
        { id: 'm2', title: 'Opus', identifier: 'claude-opus-4' },
      ],
    });
    const result = profileWriteErrors(err);
    expect(result.name).toBeUndefined();
    expect(result.general).toContain('Anthropic');
    expect(result.general).toContain('Sonnet (claude-sonnet-5)');
    expect(result.general).toContain('Opus (claude-opus-4)');
  });
});
