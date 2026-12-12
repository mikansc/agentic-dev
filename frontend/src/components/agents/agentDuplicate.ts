import type { EffortLevel } from '../../types/api';

/** Longest agent name the API accepts (`backend/app/schemas/agents.py`); the name field also caps here. */
export const AGENT_NAME_MAX_LENGTH = 200;

/** Marks a copy of an agent, as in "[downstream] Desenvolvedor - duplicado" (card 6bb01ec9, D10). */
export const DUPLICATE_SUFFIX = ' - duplicado';

/**
 * Name for the copy of `name`: the original plus the suffix, shortened when needed so it stays within
 * `AGENT_NAME_MAX_LENGTH` (D11). The user can still edit it before saving.
 */
export function duplicateName(name: string): string {
  const base = name.trim().slice(0, AGENT_NAME_MAX_LENGTH - DUPLICATE_SUFFIX.length).trimEnd();
  return `${base}${DUPLICATE_SUFFIX}`;
}

/**
 * Effort of the copy: kept only while the copied model still offers it. Without that guarantee the copy starts
 * with no explicit effort, matching the cleanup when the user picks another model (D12).
 */
export function duplicateEffort(
  effort: EffortLevel | null,
  availableEfforts: readonly EffortLevel[] | undefined,
): EffortLevel | null {
  if (effort === null) return null;
  return availableEfforts?.includes(effort) ? effort : null;
}
