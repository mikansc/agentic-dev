import { AxiosError, AxiosHeaders } from 'axios';
import { describe, expect, it } from 'vitest';
import { makeProviderProfile } from '../../test/utils';
import {
  profileChanges,
  profileCreateBody,
  profileInUseModels,
  profileNameError,
  profileTokenError,
  profileUrlError,
  profileWriteErrors,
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

describe('profileUrlError', () => {
  it.each(['https://api.z.ai/api/anthropic', 'http://localhost:8080', 'HTTPS://Example.com/v1', '  https://a.io  '])(
    'accepts %s',
    (url) => expect(profileUrlError(url)).toBeNull(),
  );

  it.each([
    ['', 'Informe a URL.'],
    ['api.z.ai', 'Comece com http:// ou https://.'],
    ['ftp://a.io', 'Comece com http:// ou https://.'],
    ['https://a io', 'Não use espaços nem caracteres de controle.'],
    ['https://', 'Informe uma URL válida.'],
    ['https://user:pw@a.io', 'Não inclua credenciais na URL.'],
    ['https://user@a.io', 'Não inclua credenciais na URL.'],
    ['https://a.io:99999', 'Informe uma URL válida.'],
    [`https://a.io/${'x'.repeat(500)}`, 'Use no máximo 500 caracteres.'],
  ])('refuses %j', (url, message) => expect(profileUrlError(url)).toBe(message));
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
  const profile = makeProviderProfile({ name: 'GLM', base_url: 'https://a.io' });

  it('trims the creation body', () => {
    expect(profileCreateBody({ name: ' GLM ', base_url: ' https://a.io ', token: ' sk ' })).toEqual({
      name: 'GLM',
      base_url: 'https://a.io',
      token: 'sk',
    });
  });

  it('leaves the token out of an edit while the field is empty', () => {
    expect(profileChanges(profile, { name: 'GLM 2', base_url: 'https://a.io', token: '' })).toEqual({ name: 'GLM 2' });
    expect(profileChanges(profile, { name: 'GLM', base_url: 'https://b.io', token: '   ' })).toEqual({ base_url: 'https://b.io' });
    expect(profileChanges(profile, { name: 'GLM', base_url: 'https://a.io', token: '' })).toEqual({});
  });

  it('sends the token once it is filled', () => {
    expect(profileChanges(profile, { name: 'GLM', base_url: 'https://a.io', token: ' new ' })).toEqual({ token: 'new' });
  });
});

describe('API errors', () => {
  it('reads the models of a 409 on delete', () => {
    const models = [{ id: 'm1', title: 'GLM 4.6', identifier: 'glm-4.6' }];
    expect(profileInUseModels(apiError(409, { code: 'provider_profile_in_use', models }))).toEqual(models);
    expect(profileInUseModels(apiError(409, { code: 'conflict' }))).toEqual([]);
    expect(profileInUseModels(new Error('x'))).toEqual([]);
  });

  it('places a 422 on its field and a 409 on the name', () => {
    expect(
      profileWriteErrors(apiError(422, { detail: [{ loc: ['body', 'base_url'], msg: 'must have a host', type: 'x' }] })),
    ).toEqual({ base_url: 'must have a host' });
    expect(profileWriteErrors(apiError(409, { detail: 'Provider profile name already in use' }))).toEqual({
      name: 'Já existe um perfil com este nome.',
    });
    expect(profileWriteErrors(new Error('offline'))).toEqual({ general: 'offline' });
  });
});
