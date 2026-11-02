/** Client-side copy of the server rules for board column names and descriptions (backend app.models.enums). */
export const MAX_PHASE_NAME = 60;
export const MAX_PHASE_DESCRIPTION = 80;

/** Blank or whitespace-only means no description. */
export const normalizeDescription = (description: string): string | null => description.trim() || null;

export interface PhaseFormErrors {
  name?: string;
  description?: string;
}

/** Title: required, at most 60 characters, unique (casefold) among the other phases. */
export function validatePhaseForm({
  name,
  description,
  otherNames,
  noun = 'fase',
}: {
  name: string;
  description: string;
  otherNames: string[];
  /** "fase", or "coluna" for the columns of a board (same limits, feature 026). */
  noun?: string;
}): PhaseFormErrors {
  const errors: PhaseFormErrors = {};
  const trimmed = name.trim();
  const folded = trimmed.toLocaleLowerCase();
  if (!trimmed) errors.name = 'Informe um título.';
  else if (trimmed.length > MAX_PHASE_NAME) errors.name = `Use no máximo ${MAX_PHASE_NAME} caracteres.`;
  else if (otherNames.some((other) => other.trim().toLocaleLowerCase() === folded))
    errors.name = `Já existe uma ${noun} com esse nome.`;
  if (description.trim().length > MAX_PHASE_DESCRIPTION)
    errors.description = `Use no máximo ${MAX_PHASE_DESCRIPTION} caracteres.`;
  return errors;
}
