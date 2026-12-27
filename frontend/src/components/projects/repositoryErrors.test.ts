import { describe, expect, it } from 'vitest';
import { apiError } from '../../test/errors';
import { dispatchErrorMessage } from './repositoryErrors';

function repoAccessError(detail: string, repositories?: Array<{ repo_url: string; label: string }>) {
  const err = apiError(403, 'repo_access_denied', detail);
  if (repositories && err.response) {
    (err.response.data as Record<string, unknown>).repositories = repositories;
  }
  return err;
}

describe('dispatchErrorMessage', () => {
  it('returns the backend message when repo_access_denied already includes the next step', () => {
    const err = repoAccessError(
      'Você não tem acesso no GitHub a: API, Web. Peça acesso a esses repositórios para disparar agentes neste projeto',
      [
        { repo_url: 'https://github.com/acme/api', label: 'API' },
        { repo_url: 'https://github.com/acme/web', label: 'Web' },
      ],
    );
    expect(dispatchErrorMessage(err)).toBe(
      'Você não tem acesso no GitHub a: API, Web. Peça acesso a esses repositórios para disparar agentes neste projeto',
    );
  });

  it('builds a named message from repositories when detail is generic or only the code', () => {
    const err = repoAccessError('repo_access_denied', [{ repo_url: 'https://github.com/acme/api', label: 'API' }]);
    expect(dispatchErrorMessage(err)).toBe(
      'Você não tem acesso no GitHub a: API. Peça acesso a esses repositórios para disparar agentes neste projeto.',
    );
  });

  it('falls back to a clear pt-BR message when repo_access_denied has no repositories payload', () => {
    const err = repoAccessError('repo_access_denied');
    expect(dispatchErrorMessage(err)).toBe(
      'Você não tem acesso no GitHub a um ou mais repositórios do projeto. Peça acesso a esses repositórios para disparar agentes neste projeto.',
    );
  });

  it('delegates other errors to errorMessage', () => {
    const err = apiError(409, 'runner_offline', 'Nenhum runner online.');
    expect(dispatchErrorMessage(err)).toBe('Nenhum runner online.');
  });
});
