import { Navigate, useNavigate, useParams } from 'react-router';
import { useProjectContext } from '../components/layout/ProjectLayout';
import { RouteTabs } from '../components/layout/RouteTabs';
import { PIPELINES_PANEL, PipelineSettings } from '../components/settings/PipelineSettings';
import { useDocumentTitle } from '../hooks/useDocumentTitle';
import { parsePipelinesTab, projectPath, SECTION_LABELS } from '../routes/paths';

export function PipelinesPage() {
  const { project } = useProjectContext();
  const navigate = useNavigate();
  const { tab: rawTab } = useParams();
  const tab = parsePipelinesTab(rawTab);
  useDocumentTitle(SECTION_LABELS.pipelines, project.name);

  if (rawTab !== undefined && rawTab !== tab) return <Navigate replace to={projectPath(project.id, 'pipelines')} />;
  return (
    <PipelineSettings
      projectId={project.id}
      tab={tab}
      tabs={
        <RouteTabs
          label="Pipelines"
          panelId={PIPELINES_PANEL}
          active={tab}
          tabs={[
            { id: 'phases', label: 'Fases da entrega', to: projectPath(project.id, 'pipelines') },
            { id: 'columns', label: 'Colunas do Kanban', to: projectPath(project.id, 'pipelines', 'columns') },
            { id: 'discover', label: 'Discover', to: projectPath(project.id, 'pipelines', 'discover') },
          ]}
        />
      }
      onOpenAgents={() => void navigate(projectPath(project.id, 'agents'))}
    />
  );
}
