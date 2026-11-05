import { errorCode, errorField, errorMessage } from '../../services/api';

function waitText(seconds: number): string {
  if (seconds < 60) return seconds === 1 ? '1 segundo' : `${seconds} segundos`;
  const minutes = Math.ceil(seconds / 60);
  return minutes === 1 ? '1 minuto' : `${minutes} minutos`;
}

/** What stopped the issues from loading, in the words of the modal (RF-19, RF-21). */
export function issuesErrorMessage(error: unknown): string {
  const code = errorCode(error);
  if (code === 'github_issues_permission_missing') {
    return 'Falta a permissão Issues: Read no GitHub App. Um administrador da instalação precisa aprovar a permissão no GitHub.';
  }
  if (code === 'github_unavailable' && errorField(error, 'reason') === 'rate_limited') {
    const seconds = errorField<number | null>(error, 'retry_after');
    return `O GitHub limitou as consultas. Tente de novo em ${seconds ? waitText(seconds) : 'alguns minutos'}.`;
  }
  if (code === 'github_unavailable') return 'Não foi possível falar com o GitHub agora. Tente de novo em instantes.';
  return errorMessage(error);
}
