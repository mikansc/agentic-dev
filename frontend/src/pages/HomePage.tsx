import { useQuery } from '@tanstack/react-query';
import { Plus, Workflow } from 'lucide-react';
import { useMemo } from 'react';
import { useNavigate } from 'react-router';
import styled from 'styled-components';
import { RecentActivity } from '../components/home/RecentActivity';
import { useShell } from '../components/layout/ShellContext';
import { ProjectCard } from '../components/projects/ProjectCard';
import { Button, EmptyState, LoadingState, Muted, Notice, Row, SectionHeader, Stack } from '../components/ui';
import { useDocumentTitle } from '../hooks/useDocumentTitle';
import { useOperationsSummary } from '../hooks/useOperationsSummary';
import { useRecentProjects } from '../hooks/useRecentProjects';
import { queryKeys } from '../hooks/useWebSocket';
import { projectPath } from '../routes/paths';
import { api, errorMessage } from '../services/api';
import type { Project, ProjectOperations } from '../types/api';

const Grid = styled.div`
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(240px, 1fr));
  gap: ${({ theme }) => theme.space(3)};
`;

function orderedProjects(projects: Project[], recent: Project[]): Project[] {
  const recentIds = new Set(recent.map((p) => p.id));
  return [...recent, ...projects.filter((p) => !recentIds.has(p.id))];
}

/**
 * The home launcher (features 037 & 038): the project portfolio with each project's live status and
 * recent activity — a lean landing, not a second dashboard. The instance operational telemetry lives
 * only in the shell's ops bar (FR-001); the page owns a single primary action (FR-002).
 */
export function HomePage() {
  useDocumentTitle('Início');
  const navigate = useNavigate();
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
  const lastUsed = recent[0];

  return (
    <Stack $gap={6} $maxWidth="1100px">
      <Stack $gap={1}>
        <h1 style={{ margin: 0, fontSize: 20 }}>Início</h1>
        <Muted>Seus projetos e a frota de agentes em um só lugar.</Muted>
      </Stack>

      <Row $gap={2} $wrap>
        <Button $variant="primary" onClick={openCreateProject}>
          <Plus size={14} aria-hidden /> Novo projeto
        </Button>
        {lastUsed && (
          <Button $variant="ghost" onClick={() => navigate(projectPath(lastUsed.id))}>
            Continuar em {lastUsed.name}
          </Button>
        )}
      </Row>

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
        <section>
          <SectionHeader title="Projetos" />
          <Grid>
            {ordered.map((project) => (
              <ProjectCard
                key={project.id}
                project={project}
                recent={recentIds.has(project.id)}
                status={statusByProject.get(project.id)}
              />
            ))}
          </Grid>
        </section>
      )}

      <section>
        <SectionHeader title="Atividade recente" />
        <RecentActivity items={summary.data?.recent ?? []} />
      </section>
    </Stack>
  );
}
