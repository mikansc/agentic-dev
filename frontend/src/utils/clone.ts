import type { CloneRemovalReason } from '../types/api';

const REMOVAL_REASON_TEXT: Record<CloneRemovalReason, string> = {
  missing: 'a pasta não foi encontrada',
  invalid_git: 'a pasta não é um repositório git válido',
  origin_mismatch: 'o repositório da pasta não corresponde ao projeto',
};

/** Human explanation of why the runner found no usable clone under its root folder (D6). */
export function removalReasonText(reason: CloneRemovalReason | null): string {
  return reason ? REMOVAL_REASON_TEXT[reason] : 'a pasta foi removida';
}
