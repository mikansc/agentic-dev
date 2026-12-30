import type { Agent, EffortLevel } from '../../types/api';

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

/**
 * Fallback configuration of the copy: keeps `fallback_model_id` and preserves `fallback_effort` only while
 * the copied fallback model still lists it (epic f80aaa16, D7).
 */
export function duplicateFallback(
  fallbackModelId: string | null,
  fallbackEffort: EffortLevel | null,
  fallbackAvailableEfforts: readonly EffortLevel[] | undefined,
): { fallback_model_id: string | null; fallback_effort: EffortLevel | null } {
  if (fallbackModelId === null) {
    return { fallback_model_id: null, fallback_effort: null };
  }
  return {
    fallback_model_id: fallbackModelId,
    fallback_effort: duplicateEffort(fallbackEffort, fallbackAvailableEfforts),
  };
}

/**
 * Selection and scope of the copy: the exact list of actions, the declined ones (epic 94ba4cc2, D1) and the skills of the original, its tags, and a copy
 * of a global agent is born global (epic 1cc2aba3, D13; epic b88e5fc2, D4). Lists are copied, so editing the form
 * never touches the original.
 */
export function duplicateSelection(agent: Pick<Agent, 'actions' | 'declined_actions' | 'skills' | 'is_global' | 'tags'>): {
  actions: string[];
  declined_actions: string[];
  skills: string[];
  is_global: boolean;
  tag_ids: string[];
} {
  return {
    actions: [...agent.actions],
    declined_actions: [...agent.declined_actions],
    skills: [...agent.skills],
    is_global: agent.is_global,
    tag_ids: agent.tags.map((tag) => tag.id),
  };
}
