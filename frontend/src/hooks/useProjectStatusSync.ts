import { useEffect } from 'react';
import { useShell } from '../components/layout/ShellContext';
import type { Project } from '../types/api';
import { useWebSocket } from './useWebSocket';

/** Keeps the project's WebSocket open and shows its name, runner and live status in the navbar. */
export function useProjectStatusSync(projectId: string, project: Project | undefined): { connected: boolean } {
  const { connected } = useWebSocket(projectId);
  const { setProjectStatus } = useShell();

  useEffect(() => {
    setProjectStatus(project ? { project, connected } : null);
  }, [project, connected, setProjectStatus]);
  useEffect(() => () => setProjectStatus(null), [setProjectStatus]);

  return { connected };
}
