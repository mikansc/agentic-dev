import { createContext, useContext } from 'react';
import type { Project } from '../../types/api';

export interface ProjectStatus {
  project: Project;
  connected: boolean;
}

/** A palette command that performs work (as opposed to a navigation target), contributed by the shell or a page. */
export interface CommandAction {
  id: string;
  label: string;
  /** Secondary text (e.g. the target project or the number of selected cards). */
  hint?: string | null;
  run: () => void;
}

/** Lets pages inside the shell talk to the navbar and the shell-level modals, and contribute palette commands. */
export interface ShellValue {
  setProjectStatus: (status: ProjectStatus | null) => void;
  openAllProjects: () => void;
  openCreateProject: () => void;
  /** Commands contributed by the shell and the active page (feature 038); shown by the command palette. */
  commands: CommandAction[];
  /** Registers a page's commands; returns an unregister to call on unmount. */
  registerCommands: (ownerId: string, actions: CommandAction[]) => () => void;
}

export const ShellContext = createContext<ShellValue>({
  setProjectStatus: () => {},
  openAllProjects: () => {},
  openCreateProject: () => {},
  commands: [],
  registerCommands: () => () => {},
});

export function useShell(): ShellValue {
  return useContext(ShellContext);
}
