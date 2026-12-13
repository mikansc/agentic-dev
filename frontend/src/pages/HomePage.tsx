import { useQuery } from '@tanstack/react-query';
import { Plus, Workflow } from 'lucide-react';
import { useMemo } from 'react';
import { Link } from 'react-router';
import styled from 'styled-components';
import { RecentActivity } from '../components/home/RecentActivity';
import { useShell } from '../components/layout/ShellContext';
import { ProjectStatusChip } from '../components/projects/ProjectStatusChip';
import { Badge, Button, EmptyState, LoadingState, Muted, Notice, PageHeader, SectionHeader, Stack } from '../components/ui';
import { useDocumentTitle } from '../hooks/useDocumentTitle';
import { useOperationsSummary } from '../hooks/useOperationsSummary';
import { useRecentProjects } from '../hooks/useRecentProjects';
import { queryKeys } from '../hooks/useWebSocket';
import { projectPath } from '../routes/paths';
import { api, errorMessage } from '../services/api';
import type { Project, ProjectOperations } from '../types/api';

const NameText = styled.span`
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  font-size: ${({ theme }) => theme.fontSize.base};
  font-weight: 600;
  color: ${({ theme }) => theme.colors.text};
`;

const Registry = styled.ul`
  list-style: none;
  margin: 0;
  padding: 0;
  background: ${({ theme }) => theme.colors.surface};
  border: 1px solid ${({ theme }) => theme.colors.border};
  border-radius: ${({ theme }) => theme.radii.md};
  overflow: hidden;
  & > li + li {
    border-top: 1px solid ${({ theme }) => theme.colors.border};
  }
`;

const RegistryRow = styled(Link)`
  display: grid;
  grid-template-columns: minmax(0, 1.1fr) minmax(0, 1.6fr) auto;
  align-items: center;
  gap: ${({ theme }) => theme.space(4)};
  padding: ${({ theme }) => theme.space(3)} ${({ theme }) => theme.space(4)};
  color: inherit;
  text-decoration: none;
  transition: background ${({ theme }) => theme.transition.fast};
  &:hover {
    background: ${({ theme }) => theme.colors.surfaceRaised};
  }
  &:hover ${NameText} {
    color: ${({ theme }) => theme.colors.primary};
  }
  &:focus-visible {
    outline: 2px solid ${({ theme }) => theme.colors.primary};
    outline-offset: -2px;
  }
  @media (max-width: 720px) {
    grid-template-columns: minmax(0, 1fr) auto;
    ${Muted} {
      display: none;
    }
  }
`;

const NameCell = styled.span`
  display: flex;
  align-items: center;
  gap: ${({ theme }) => theme.space(2)};
  min-width: 0;
`;

const StatusCell = styled.span`
  display: flex;
  align-items: center;
  justify-content: flex-end;
  min-width: 0;
`;

function orderedProjects(projects: Project[], recent: Project[]): Project[] {
  const recentIds = new Set(recent.map((p) => p.id));
  return [...recent, ...projects.filter((p) => !recentIds.has(p.id))];
}

/**
 * The home launcher (features 037 & 038): the project portfolio as a scannable registry, each row
 * carrying its repository and live status, over the recent-activity feed. The instance operational
 * telemetry lives only in the shell's ops bar (FR-001); the page owns a single primary action (FR-002).
 */
export function HomePage() {
  useDocumentTitle('Início');
  const { openCreateProject } = useShell();
  const projects = useQuery({ queryKey: queryKeys.projects, queryFn: api.listProjects });
  const { recent } = useRecentProjects(projects.data);
  const summary = useOperationsSummary();

  const ordered = useMemo(() => orderedProjects(projects.data ?? [], recent), [projects.data, recent]);
  const recentIds = useMemo(() => new Set(recent.map((p) => p.id)), [recent]);
  const statusByProject = useMemo(() => {
    const map = new Map<string, ProjectOperations>();
    for (const entry of summary.data?.projects ?? []) map.set(entry.project_id, entry);
    return map;
  }, [summary.data]);

  return (
    <Stack className="home-launcher" $gap={6}>
      <PageHeader
        $bordered
        $align="flex-end"
        title="Início"
        description="Seus projetos e a frota de agentes em um só lugar."
        actions={
          <Button $variant="primary" onClick={openCreateProject}>
            <Plus size={14} aria-hidden /> Novo projeto
          </Button>
        }
      />

      <Stack as="section" $gap={3}>
        <SectionHeader title="Projetos" />
        {projects.isPending ? (
          <LoadingState label="Carregando projetos…" />
        ) : projects.isError ? (
          <Notice
            $tone="danger"
            action={
              <Button $variant="ghost" $size="sm" onClick={() => void projects.refetch()}>
                Tentar novamente
              </Button>
            }
          >
            Não foi possível carregar seus projetos. {errorMessage(projects.error)}
          </Notice>
        ) : ordered.length === 0 ? (
          <EmptyState
            icon={<Workflow size={28} />}
            title="Nenhum projeto ainda"
            description="Crie um projeto vinculado a um repositório GitHub. Cada projeto vira um quadro Kanban onde os agentes executam o trabalho."
            action={
              <Button $variant="primary" onClick={openCreateProject}>
                <Plus size={14} aria-hidden /> Criar o primeiro projeto
              </Button>
            }
          />
        ) : (
          <Registry>
            {ordered.map((project) => {
              const status = statusByProject.get(project.id);
              return (
                <li key={project.id}>
                  <RegistryRow to={projectPath(project.id)}>
                    <NameCell>
                      <NameText>{project.name}</NameText>
                      {recentIds.has(project.id) && <Badge $tone="neutral">Recente</Badge>}
                    </NameCell>
                    <Muted $mono>{project.repo_url}</Muted>
                    <StatusCell>
                      <ProjectStatusChip
                        running={status?.running ?? 0}
                        queued={status?.queued ?? 0}
                        failed={status?.failed ?? 0}
                      />
                    </StatusCell>
                  </RegistryRow>
                </li>
              );
            })}
          </Registry>
        )}
      </Stack>

      <Stack as="section" $gap={3}>
        <SectionHeader title="Atividade recente" />
        <RecentActivity items={summary.data?.recent ?? []} />
      </Stack>
    </Stack>
  );
}
