import type { ContextDefaultField, ContextExtra, ContextManifest } from '../../types/api';
import { contextLimits, EXTRA_DESCRIPTION_MAX, type ContextLimits } from './contextLimits';

export const DEFAULT_FIELDS: ContextDefaultField[] = ['summary', 'decisions', 'pending', 'risks', 'refs'];

export const DEFAULT_FIELD_LABELS: Record<ContextDefaultField, string> = {
  summary: 'Resumo',
  decisions: 'Decisões',
  pending: 'Pendências',
  risks: 'Riscos',
  refs: 'Referências',
};

/** The default of a new agent (RF-02): reads card, epic and every default field of all producers; delivers nothing. */
export function defaultManifest(): ContextManifest {
  return {
    schema_version: 1,
    read: { card: true, epic: true, scope: false, source: 'all_producers', default_fields: [...DEFAULT_FIELDS], extras: [] },
    produce: null,
  };
}

export function newExtra(limits: ContextLimits = contextLimits): ContextExtra {
  return { key: '', description: '', max_chars: limits.maxCharsDefault };
}

export function totalExtraChars(extras: ContextExtra[]): number {
  return extras.reduce((sum, extra) => sum + extra.max_chars, 0);
}

/** Problems that would make the API reject the manifest, in the same terms as the backend validators. */
export function manifestErrors(manifest: ContextManifest, limits: ContextLimits = contextLimits): string[] {
  const errors: string[] = [];
  const extras = manifest.produce?.extras ?? [];
  const keys = extras.map((extra) => extra.key);
  for (const key of [...keys, ...manifest.read.extras]) {
    const reserved = (DEFAULT_FIELDS as string[]).includes(key);
    if (key.length < limits.keyMinLength || key.length > limits.keyMaxLength || !limits.keyPattern.test(key) || reserved) {
      errors.push(
        `A chave "${key}" é inválida: use ${limits.keyMinLength} a ${limits.keyMaxLength} caracteres, começando com letra minúscula (a-z, 0-9 e _), sem repetir um campo padrão.`,
      );
    }
  }
  if (new Set(keys).size !== keys.length) errors.push('As chaves dos extras devem ser únicas por agente.');
  if (new Set(manifest.read.extras).size !== manifest.read.extras.length) errors.push('Os extras assinados não podem repetir.');
  if (extras.length > limits.maxCount) errors.push(`No máximo ${limits.maxCount} extras por agente.`);
  for (const extra of extras) {
    if (!Number.isInteger(extra.max_chars) || extra.max_chars < limits.maxCharsMin || extra.max_chars > limits.maxCharsMax) {
      errors.push(`O limite de "${extra.key}" deve ficar entre ${limits.maxCharsMin} e ${limits.maxCharsMax} caracteres.`);
    }
    if (extra.description.length > EXTRA_DESCRIPTION_MAX) {
      errors.push(`A descrição de "${extra.key}" tem no máximo ${EXTRA_DESCRIPTION_MAX} caracteres.`);
    }
  }
  if (totalExtraChars(extras) > limits.extrasTotalMaxChars) {
    errors.push(`Os extras somam no máximo ${limits.extrasTotalMaxChars} caracteres.`);
  }
  return errors;
}
