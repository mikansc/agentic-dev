import { createContext, useContext } from 'react';
import type { Project } from '../../types/api';

export interface ProjectStatus {
  project: Project;
  connected: boolean;
}

/** Lets pages inside the shell talk to the navbar and the shell-level modals. */
export interface ShellValue {
  setProjectStatus: (status: ProjectStatus | null) => void;
  openAllProjects: () => void;
}

export const ShellContext = createContext<ShellValue>({ setProjectStatus: () => {}, openAllProjects: () => {} });

export function useShell(): ShellValue {
  return useContext(ShellContext);
}
