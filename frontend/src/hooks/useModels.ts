import { useQuery, type QueryClient } from '@tanstack/react-query';
import { api } from '../services/api';
import { queryKeys } from './useWebSocket';

/** The instance's model catalog, by title. */
export function useModels() {
  return useQuery({ queryKey: queryKeys.models, queryFn: api.listModels });
}

/** After a catalog write. The settings area has no project socket, so AGENTS_CHANGED does not refresh these here. */
export function invalidateModelQueries(client: QueryClient): void {
  for (const queryKey of [queryKeys.models, ['agents'], ['pipeline'], ['boardPipeline'], ['cardChain']]) {
    void client.invalidateQueries({ queryKey });
  }
}
