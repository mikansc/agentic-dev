import { useQuery } from '@tanstack/react-query';
import { Plus, Workflow } from 'lucide-react';
import { useMemo } from 'react';
import { useNavigate } from 'react-router';
import styled from 'styled-components';
import { RecentActivity } from '../components/home/RecentActivity';
import { OperationsStrip } from '../components/operations/OperationsStrip';
import { ProjectCard } from '../components/projects/ProjectCard';
import { useShell } from '../components/layout/ShellContext';
import { Button, EmptyState, LoadingState, Muted, Notice, SectionHeader } from '../components/ui';
import { useDocumentTitle } from '../hooks/useDocumentTitle';
import { useOperationsSummary } from '../hooks/useOperationsSummary';
import { useRecentProjects } from '../hooks/useRecentProjects';
import { queryKeys } from '../hooks/useWebSocket';
import { projectPath } from '../routes/paths';
import { api, errorMessage } from '../services/api';
import type { Project } from '../types/api';

const Stack = styled.div`
  display: flex;
  flex-direction: column;
  gap: ${({ theme }) => theme.space(6)};
  max-width: 1100px;
`;

const Header = styled.header`
  display: flex;
  flex-direction: column;
  gap: ${({ theme }) => theme.space(1)};
  h1 { margin: 0; font-size: 20px; font-weight: 700; }
`;

const Actions = styled.div`
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: ${({ theme }) => theme.space(2)};
`;

const Grid = styled.div`
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(240px, 1fr));
  gap: ${({ theme }) => theme.space(3)};
`;

function orderedProjects(projects: Project[], recent: Project[]): Project[] {
  const recentIds = new Set(recent.map((p) => p.id));
  return [...recent, ...projects.filter((p) => !recentIds.has(p.id))];
}

/** The home surface (feature 037): the portfolio, the operating picture and recent activity. */
export function HomePage() {
  useDocumentTitle('Início');
  const navigate = useNavigate();
  const { openCreateProject } = useShell();
  const projects = useQuery({ queryKey: queryKeys.projects, queryFn: api.listProjects });
  const { recent } = useRecentProjects(projects.data);
  const summary = useOperationsSummary();

  const ordered = useMemo(() => orderedProjects(projects.data ?? [], recent), [projects.data, recent]);
  const lastUsed = recent[0];

  return (
    <Stack>
      <Header>
        <h1>Início</h1>
        <Muted>Seus projetos e a frota de agentes em um só lugar.</Muted>
      </Header>

      <OperationsStrip panel />

      <Actions>
        <Button $variant="primary" onClick={openCreateProject}>
          <Plus size={14} aria-hidden /> Novo projeto
        </Button>
        {lastUsed && (
          <Button $variant="ghost" onClick={() => navigate(projectPath(lastUsed.id))}>
            Continuar em {lastUsed.name}
          </Button>
        )}
      </Actions>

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
                recent={recent.some((p) => p.id === project.id)}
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
