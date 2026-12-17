import type { CatalogModel } from '../../types/api';
import { normalize } from '../../utils/text';

/**
 * In-memory, case- and accent-insensitive catalog search by model title.
 * Preserves the original API order and returns `models` untouched when `query` is empty.
 */
export function filterModelsByTitle(models: CatalogModel[], query: string): CatalogModel[] {
  const needle = normalize(query.trim());
  if (needle === '') return models;
  return models.filter((model) => normalize(model.title).includes(needle));
}
