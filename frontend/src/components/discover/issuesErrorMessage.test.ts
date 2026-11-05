import { AxiosError, AxiosHeaders } from 'axios';
import { describe, expect, it } from 'vitest';
import { issuesErrorMessage } from './issuesErrorMessage';

function apiError(status: number, data: object) {
  const config = { headers: new AxiosHeaders() };
  return new AxiosError(String(status), 'ERR_BAD_RESPONSE', config, null, {
    status,
    statusText: '',
    headers: {},
    config,
    data,
  });
}

const limit = (retry_after: number | null) =>
  apiError(503, { detail: 'GitHub is unavailable', code: 'github_unavailable', reason: 'rate_limited', retry_after });

describe('issuesErrorMessage', () => {
  it('says which permission is missing and who approves it', () => {
    const message = issuesErrorMessage(apiError(403, { detail: 'x', code: 'github_issues_permission_missing' }));
    expect(message).toContain('Issues: Read');
    expect(message).toContain('administrador da instalação');
  });

  it.each([
    [1, '1 segundo.'],
    [45, '45 segundos.'],
    [60, '1 minuto.'],
    [61, '2 minutos.'],
    [0, 'alguns minutos.'],
    [null, 'alguns minutos.'],
  ])('says how long to wait for a limit of %s seconds', (seconds, wait) => {
    expect(issuesErrorMessage(limit(seconds))).toBe(`O GitHub limitou as consultas. Tente de novo em ${wait}`);
  });

  it('does not take any failure of GitHub for a limit', () => {
    expect(issuesErrorMessage(apiError(503, { detail: 'GitHub answered 403', code: 'github_unavailable' }))).toBe(
      'Não foi possível falar com o GitHub agora. Tente de novo em instantes.',
    );
  });

  it('keeps the text of a search GitHub refused', () => {
    const detail = 'O GitHub recusou esta busca. Confira o termo, os labels e o acesso ao repositório.';
    expect(issuesErrorMessage(apiError(422, { detail, code: 'validation_error' }))).toBe(detail);
  });

  it('falls back to the message of any other error', () => {
    expect(issuesErrorMessage(new Error('Network Error'))).toBe('Network Error');
  });
});
