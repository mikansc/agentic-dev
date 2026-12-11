import { createContext, useContext } from 'react';
import type { Project, TaskCard } from '../../types/api';

export interface ProjectContextValue {
  project: Project;
  connected: boolean;
  openCard: (card: TaskCard) => void;
  /** Opens again the clone confirmation this tab closed without answering (epic 3a00a718, D12). */
  reviewClone?: () => void;
}

export const ProjectContext = createContext<ProjectContextValue | null>(null);

export function useProjectContext(): ProjectContextValue {
  const value = useContext(ProjectContext);
  if (!value) throw new Error('useProjectContext must be used inside ProjectLayout');
  return value;
}
