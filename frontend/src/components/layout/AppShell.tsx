import { useQueryClient } from '@tanstack/react-query';
import { LayoutTemplate } from 'lucide-react';
import { useCallback, useMemo, useState } from 'react';
import { Outlet, useLocation, useNavigate } from 'react-router';
import styled from 'styled-components';
import { useRecentProjects } from '../../hooks/useRecentProjects';
import { useSelectedProject } from '../../hooks/useSelectedProject';
import { useSidebarCollapsed } from '../../hooks/useSidebarCollapsed';
import { useCommandPalette } from '../../hooks/useCommandPalette';
import { queryKeys } from '../../hooks/useWebSocket';
import {
  isNotesPath,
  isRunnerPath,
  isSettingsPath,
  parseProjectPath,
  RUNNER_PATH,
  TEMPLATES_LABEL,
  TEMPLATES_PATH,
} from '../../routes/paths';
import { AllProjectsModal } from '../projects/AllProjectsModal';
import { ProjectForm } from '../projects/ProjectForm';
import { OperationsStrip } from '../operations/OperationsStrip';
import { IconLink, PageContainer, Row, ToastProvider } from '../ui';
import { CommandPalette } from './CommandPalette';
import { Navbar } from './Navbar';
import { ShellContext, type CommandAction, type ProjectStatus } from './ShellContext';
import { ProjectSettingsSidebar, ProjectSidebar, SettingsSidebar } from './Sidebar';

const Shell = styled.div`
  display: grid;
  grid-template-rows: auto auto 1fr;
  height: 100%;
  min-width: 0;
`;

const OpsBar = styled(Row).attrs({ $gap: 0, $wrap: false })`
  padding: ${({ theme }) => theme.space(2)} ${({ theme }) => theme.space(4)};
  border-bottom: 1px solid ${({ theme }) => theme.colors.border};
  background: ${({ theme }) => theme.colors.surface};
  min-width: 0;
`;

const Body = styled.div`
  display: grid;
  grid-template-columns: auto 1fr;
  min-height: 0;
  min-width: 0;
`;

const Main = styled.main`
  padding: ${({ theme }) => theme.space(5)};
  overflow: auto;
  min-width: 0;
  display: flex;
  flex-direction: column;
  gap: ${({ theme }) => theme.space(4)};
`;

export function AppShell() {
  const queryClient = useQueryClient();
  const navigate = useNavigate();
  const { touch } = useRecentProjects(undefined);
  const [creating, setCreating] = useState(false);
  const [viewingAll, setViewingAll] = useState(false);
  const [status, setProjectStatus] = useState<ProjectStatus | null>(null);
  const [collapsed, toggleSidebar] = useSidebarCollapsed();
  const palette = useCommandPalette();
  // Palette command registry: the shell contributes its own, pages register theirs (feature 038).
  const [registries, setRegistries] = useState<Record<string, CommandAction[]>>({});
  const registerCommands = useCallback((ownerId: string, actions: CommandAction[]) => {
    setRegistries((prev) => ({ ...prev, [ownerId]: actions }));
    return () =>
      setRegistries((prev) => {
        if (!(ownerId in prev)) return prev;
        const next = { ...prev };
        delete next[ownerId];
        return next;
      });
  }, []);
  const commands = useMemo<CommandAction[]>(
    () => [
      { id: 'shell:new-project', label: 'Novo projeto', run: () => setCreating(true) },
      ...Object.values(registries).flat(),
    ],
    [registries],
  );
  const shell = useMemo(
    () => ({
      setProjectStatus,
      openAllProjects: () => setViewingAll(true),
      openCreateProject: () => setCreating(true),
      commands,
      registerCommands,
    }),
    [commands, registerCommands],
  );
  const { pathname } = useLocation();
  const current = parseProjectPath(pathname);
  const currentId = current?.projectId;
  // App-level pages outside any project (/runner, /notes) keep the sidebar of the most recent one, to go back.
  const { projectId: selectedId } = useSelectedProject();
  const recentProjectId = isRunnerPath(pathname) || isNotesPath(pathname) ? selectedId : undefined;

  return (
    <ShellContext.Provider value={shell}>
      <ToastProvider scope={currentId}>
        <Shell>
          <Navbar onCreateProject={() => setCreating(true)} onViewAll={() => setViewingAll(true)} />
          <OpsBar $justify="space-between">
            <OperationsStrip connected={status?.connected} />
            <IconLink to={TEMPLATES_PATH} $tone="muted" $size="md">
              <LayoutTemplate size={14} aria-hidden /> {TEMPLATES_LABEL}
            </IconLink>
          </OpsBar>
          <Body>
            {currentId && current?.section === 'settings' ? (
              <ProjectSettingsSidebar projectId={currentId} collapsed={collapsed} onToggle={toggleSidebar} />
            ) : currentId ? (
              <ProjectSidebar projectId={currentId} collapsed={collapsed} onToggle={toggleSidebar} />
            ) : recentProjectId ? (
              <ProjectSidebar projectId={recentProjectId} collapsed={collapsed} onToggle={toggleSidebar} />
            ) : isSettingsPath(pathname) ? (
              <SettingsSidebar collapsed={collapsed} onToggle={toggleSidebar} />
            ) : (
              <div />
            )}
            <Main>
              <PageContainer>
                <Outlet />
              </PageContainer>
            </Main>
          </Body>
          {viewingAll && (
            <AllProjectsModal
              onClose={() => setViewingAll(false)}
              onCreateProject={() => {
                setViewingAll(false);
                setCreating(true);
              }}
            />
          )}
          {creating && (
            <ProjectForm
              onClose={() => setCreating(false)}
              onCreated={(p) => {
                setCreating(false);
                void queryClient.invalidateQueries({ queryKey: queryKeys.projects });
                touch(p.id);
                // The runner page shows whether one of the user's machines already serves the new project.
                void navigate(RUNNER_PATH);
              }}
            />
          )}
          <CommandPalette open={palette.open} onClose={() => palette.setOpen(false)} />
        </Shell>
      </ToastProvider>
    </ShellContext.Provider>
  );
}
