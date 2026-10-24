import { useQuery } from '@tanstack/react-query';
import { Bot, BrainCircuit, FolderGit2, KanbanSquare, Layers, Plus, Settings2 } from 'lucide-react';
import { useState } from 'react';
import styled from 'styled-components';
import { queryKeys, useWebSocket } from '../../hooks/useWebSocket';
import { api, errorMessage } from '../../services/api';
import { Button, ErrorText, Muted, Row } from '../../styles/ui';
import type { ProjectCreated, TaskCard } from '../../types/api';
import { AgentCatalog } from '../agents/AgentCatalog';
import { DeliveriesView } from '../delivery/DeliveriesView';
import { Board } from '../kanban/Board';
import { ProjectForm } from '../projects/ProjectForm';
import { RunnerSetup } from '../projects/RunnerSetup';
import { PipelineSettings } from '../settings/PipelineSettings';
import { LogViewer } from '../terminal/LogViewer';

const Shell = styled.div`
  display: grid;
  grid-template-columns: 240px 1fr;
  height: 100%;
  @media (max-width: 760px) { grid-template-columns: 1fr; }
`;

const Sidebar = styled.aside`
  border-right: 1px solid ${({ theme }) => theme.colors.border};
  background: ${({ theme }) => theme.colors.surface};
  padding: ${({ theme }) => theme.space(4)};
  display: flex;
  flex-direction: column;
  gap: ${({ theme }) => theme.space(3)};
`;

const Brand = styled.div`
  display: flex;
  align-items: center;
  gap: 8px;
  font-weight: 700;
  font-size: 15px;
`;

const ProjectButton = styled.button<{ $active: boolean }>`
  display: flex;
  align-items: center;
  gap: 8px;
  width: 100%;
  padding: 8px 10px;
  border-radius: ${({ theme }) => theme.radii.sm};
  border: none;
  text-align: left;
  cursor: pointer;
  background: ${({ $active, theme }) => ($active ? theme.colors.primaryMuted : 'transparent')};
  &:hover { background: ${({ theme }) => theme.colors.surfaceRaised}; }
`;

const Dot = styled.span<{ $on: boolean }>`
  width: 8px;
  height: 8px;
  border-radius: 50%;
  flex-shrink: 0;
  background: ${({ $on, theme }) => ($on ? theme.colors.success : theme.colors.border)};
`;

const Main = styled.main`
  padding: ${({ theme }) => theme.space(5)};
  overflow: auto;
  display: flex;
  flex-direction: column;
  gap: ${({ theme }) => theme.space(4)};
`;

const Tabs = styled.nav`
  display: flex;
  gap: 4px;
  border-bottom: 1px solid ${({ theme }) => theme.colors.border};
`;

const Tab = styled.button<{ $active: boolean }>`
  display: inline-flex;
  align-items: center;
  gap: 6px;
  padding: 8px 12px;
  border: none;
  background: none;
  cursor: pointer;
  border-bottom: 2px solid ${({ $active, theme }) => ($active ? theme.colors.primary : 'transparent')};
  color: ${({ $active, theme }) => ($active ? theme.colors.text : theme.colors.textMuted)};
`;

const Pill = styled.span<{ $on: boolean }>`
  display: inline-flex;
  align-items: center;
  gap: 6px;
  padding: 3px 10px;
  border-radius: 999px;
  font-size: 12px;
  background: ${({ theme }) => theme.colors.surfaceRaised};
  color: ${({ $on, theme }) => ($on ? theme.colors.success : theme.colors.textMuted)};
`;

type TabId = 'board' | 'deliveries' | 'pipeline' | 'agents' | 'runner';

function ProjectWorkspace({ projectId, freshToken }: { projectId: string; freshToken: string | null }) {
  const project = useQuery({ queryKey: queryKeys.project(projectId), queryFn: () => api.getProject(projectId) });
  const { connected } = useWebSocket(projectId);
  const [tab, setTab] = useState<TabId>(freshToken ? 'runner' : 'board');
  const [openCard, setOpenCard] = useState<TaskCard | null>(null);

  if (project.isLoading) return <Muted>Carregando projeto…</Muted>;
  if (project.error || !project.data) return <ErrorText>{errorMessage(project.error)}</ErrorText>;
  const p = project.data;

  return (
    <>
      <Row $justify="space-between">
        <div>
          <h1 style={{ margin: 0, fontSize: 20 }}>{p.name}</h1>
          <a href={p.repo_url} target="_blank" rel="noreferrer">
            {p.repo_url}
          </a>
        </div>
        <Row>
          <Pill $on={p.runner_online} data-testid="runner-status">
            <Dot $on={p.runner_online} /> Runner {p.runner_online ? 'online' : 'offline'}
          </Pill>
          <Pill $on={connected} title="Conexão em tempo real com o backend">
            <Dot $on={connected} /> {connected ? 'Tempo real' : 'Reconectando…'}
          </Pill>
        </Row>
      </Row>
      <Tabs>
        <Tab $active={tab === 'board'} onClick={() => setTab('board')}>
          <KanbanSquare size={15} /> Kanban
        </Tab>
        <Tab $active={tab === 'deliveries'} onClick={() => setTab('deliveries')}>
          <Layers size={15} /> Entregas
        </Tab>
        <Tab $active={tab === 'pipeline'} onClick={() => setTab('pipeline')}>
          <Settings2 size={15} /> Pipelines
        </Tab>
        <Tab $active={tab === 'agents'} onClick={() => setTab('agents')}>
          <BrainCircuit size={15} /> Agentes
        </Tab>
        <Tab $active={tab === 'runner'} onClick={() => setTab('runner')}>
          <Bot size={15} /> Runner
        </Tab>
      </Tabs>
      {tab === 'board' && <Board projectId={p.id} onOpenCard={setOpenCard} />}
      {tab === 'deliveries' && <DeliveriesView projectId={p.id} onOpenCard={setOpenCard} />}
      {tab === 'pipeline' && <PipelineSettings projectId={p.id} onOpenAgents={() => setTab('agents')} />}
      {tab === 'agents' && <AgentCatalog projectId={p.id} />}
      {tab === 'runner' && <RunnerSetup project={p} freshToken={freshToken} />}
      {openCard && <LogViewer key={openCard.id} card={openCard} onClose={() => setOpenCard(null)} />}
    </>
  );
}

export function AppShell() {
  const projects = useQuery({ queryKey: queryKeys.projects, queryFn: api.listProjects });
  const [selected, setSelected] = useState<string | null>(null);
  const [creating, setCreating] = useState(false);
  const [created, setCreated] = useState<ProjectCreated | null>(null);
  const projectId = selected ?? projects.data?.[0]?.id ?? null;

  return (
    <Shell>
      <Sidebar>
        <Brand>
          <Bot size={18} /> Agentic Dev
        </Brand>
        <Muted>Projetos</Muted>
        {projects.error && <ErrorText>{errorMessage(projects.error)}</ErrorText>}
        {projects.data?.map((p) => (
          <ProjectButton key={p.id} $active={p.id === projectId} onClick={() => setSelected(p.id)}>
            <FolderGit2 size={15} />
            <span style={{ flex: 1, overflow: 'hidden', textOverflow: 'ellipsis' }}>{p.name}</span>
            <Dot $on={p.runner_online} title={p.runner_online ? 'Runner online' : 'Runner offline'} />
          </ProjectButton>
        ))}
        <Button onClick={() => setCreating(true)}>
          <Plus size={14} /> Novo projeto
        </Button>
      </Sidebar>
      <Main>
        {projectId ? (
          <ProjectWorkspace
            key={projectId}
            projectId={projectId}
            freshToken={created?.id === projectId ? created.runner_token : null}
          />
        ) : (
          <Muted>{projects.isLoading ? 'Carregando…' : 'Crie um projeto vinculado a um repositório GitHub para começar.'}</Muted>
        )}
      </Main>
      {creating && (
        <ProjectForm
          onClose={() => setCreating(false)}
          onCreated={(p) => {
            setCreating(false);
            setCreated(p);
            setSelected(p.id);
          }}
        />
      )}
    </Shell>
  );
}
