import { errorCode, errorField, errorMessage } from '../../services/api';

/** pt-BR fallback messages for repository-related error codes (D21). */
export const REPOSITORY_ERRORS: Record<string, string> = {
  repo_access_denied: 'Você não tem acesso a um ou mais repositórios no GitHub. Peça acesso ou escolha outros.',
  github_unavailable: 'Não foi possível falar com o GitHub agora. Tente de novo em instantes.',
  github_authorization_required: 'Reautorize o GitHub para gerenciar os repositórios do projeto.',
  duplicate_repository: 'Este repositório já está vinculado ao projeto. Edite o vínculo existente ou escolha outro.',
  duplicate_alias: 'Já existe um vínculo ativo com este rótulo. Escolha outro rótulo.',
  last_repository: 'Não é possível desvincular o último repositório ativo do projeto. Inclua outro repositório antes.',
  repository_unlink_blocked:
    'O repositório ainda tem trabalho ativo no projeto. Arquive os cards e conclua ou arquive os épicos antes de desvincular.',
  repository_unlinked: 'Este vínculo está desvinculado e somente leitura. Inclua o repositório novamente para reativá-lo.',
  repository_required: 'Informe ao menos um repositório para o projeto.',
  no_affected_repositories:
    'Nenhuma decisão técnica cita um repositório do projeto. Revise as decisões para indicar os repositórios afetados.',
  runner_outdated:
    'Atualize o Local Runner para a versão mais recente (v16+) para executar ações multi-repositório.',
};

/** Backend messages already name the repository (D21); use the mapped text only when the body is just the code. */
export function repositoryErrorMessage(error: unknown, errors: Record<string, string> = REPOSITORY_ERRORS): string {
  const code = errorCode(error);
  const message = errorMessage(error);
  const mapped = code ? errors[code] : undefined;
  return mapped && (!message || message === code) ? mapped : message;
}

/** Maps dispatch errors, naming denied repositories and the next step on `repo_access_denied` (D20, D21). */
export function dispatchErrorMessage(error: unknown): string {
  if (errorCode(error) === 'repo_access_denied') {
    const message = errorMessage(error);
    if (message && message !== 'repo_access_denied' && message.includes('Peça acesso')) {
      return message;
    }
    const repositories = errorField<Array<{ label?: string; repo_url?: string }>>(error, 'repositories');
    if (Array.isArray(repositories) && repositories.length > 0) {
      const names = repositories.map((item) => item.label || item.repo_url).filter(Boolean).join(', ');
      if (names) {
        return `Você não tem acesso no GitHub a: ${names}. Peça acesso a esses repositórios para disparar agentes neste projeto.`;
      }
    }
    return 'Você não tem acesso no GitHub a um ou mais repositórios do projeto. Peça acesso a esses repositórios para disparar agentes neste projeto.';
  }
  return errorMessage(error);
}
