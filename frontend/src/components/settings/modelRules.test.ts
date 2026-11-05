import { AxiosError, AxiosHeaders } from 'axios';
import { makeModel, makeModelUsage } from '../../test/utils';
import { identifierError, modelChanges, modelWriteErrors, titleError, usageSummary } from './modelRules';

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

  it('accepts a valid identifier with spaces around it', () => {
    expect(identifierError(' claude-sonnet-5 ')).toBeNull();
    expect(identifierError('claude-sonnet-5[1m]')).toBeNull();
  });
});

describe('modelChanges', () => {
  const model = makeModel({ title: 'Sonnet', identifier: 'claude-sonnet-5' });

  it('sends only the fields that changed, trimmed', () => {
    expect(modelChanges(model, { title: ' Rápido ', identifier: 'claude-sonnet-5' })).toEqual({ title: 'Rápido' });
    expect(modelChanges(model, { title: 'Sonnet', identifier: 'claude-opus-5' })).toEqual({ identifier: 'claude-opus-5' });
    expect(modelChanges(model, { title: 'Rápido', identifier: 'x' })).toEqual({ title: 'Rápido', identifier: 'x' });
  });

  it('sends nothing when only the spaces around a value changed', () => {
    expect(modelChanges(model, { title: 'Sonnet ', identifier: ' claude-sonnet-5' })).toEqual({});
  });

  it('leaves out an untouched identifier imported with stray spaces', () => {
    const imported = makeModel({ identifier: ' sonnet legado ' });
    expect(modelChanges(imported, { title: 'Novo', identifier: ' sonnet legado ' })).toEqual({ title: 'Novo' });
  });
});

describe('usageSummary', () => {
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
});

describe('modelWriteErrors', () => {
  it('puts the conflicts of the API on their fields, in Portuguese', () => {
    expect(modelWriteErrors(apiError(409, { detail: 'Model title already in use', code: 'conflict' }))).toEqual({
      title: 'Já existe um modelo com este título.',
    });
    expect(modelWriteErrors(apiError(409, { detail: 'Model identifier already in use', code: 'conflict' }))).toEqual({
      identifier: 'Já existe um modelo com este identificador.',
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
