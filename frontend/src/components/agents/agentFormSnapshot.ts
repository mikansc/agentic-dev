import type { AgentInput, ContextManifest } from '../../types/api';

/** Comma-separated skills as the form saves them: split, trimmed, blanks dropped. */
export function parseSkills(text: string): string[] {
  return text.split(',').map((s) => s.trim()).filter(Boolean);
}

/**
 * Stable text of what the form would save, used to tell whether the user changed anything (D9).
 * Action lists are sorted so order alone never marks the form as changed (epic 94ba4cc2, D3). Keys are listed in a fixed order so equal content always yields equal text; `skills` come from the
 * raw text field (normalized). The caller passes the initial manifest while the section is untouched.
 */
export function agentFormSnapshot(
  form: AgentInput,
  skillsText: string,
  manifest: ContextManifest,
): string {
  return JSON.stringify([
    form.name,
    form.description,
    form.model_id,
    form.prompt,
    parseSkills(skillsText),
    [...form.actions].sort(),
    [...form.declined_actions].sort(),
    form.command,
    form.can_write,
    form.effort,
    form.fallback_model_id,
    form.fallback_effort,
    Boolean(form.is_global),
    form.tag_ids,
    manifest,
  ]);
}
