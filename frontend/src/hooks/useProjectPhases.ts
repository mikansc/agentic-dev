import { useQuery } from '@tanstack/react-query';
import { api } from '../services/api';
import type { DeliveryPhase, PhaseConfig, ProjectPhase } from '../types/api';
import { queryKeys } from './useWebSocket';

/** The project's delivery phases in order. `nameOf` falls back to the key while loading. */
export function useProjectPhases(projectId: string): {
  config: PhaseConfig | undefined;
  phases: ProjectPhase[];
  nameOf: (key: DeliveryPhase) => string;
} {
  const query = useQuery({ queryKey: queryKeys.phases(projectId), queryFn: () => api.getPhases(projectId) });
  const phases = query.data?.phases ?? [];
  return {
    config: query.data,
    phases,
    nameOf: (key) => phases.find((p) => p.key === key)?.name ?? key,
  };
}
