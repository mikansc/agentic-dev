import { Navigate, useNavigate, useParams } from 'react-router';
import { useProjectContext } from '../components/layout/ProjectLayout';
import { RouteTabs } from '../components/layout/RouteTabs';
import { DeliveryPhasesTab } from '../components/settings/DeliveryPhasesTab';
import { PIPELINES_PANEL, PipelineSettings } from '../components/settings/PipelineSettings';
import { useDocumentTitle } from '../hooks/useDocumentTitle';
import { parsePipelinesTab, projectPath, projectSettingsPath, PROPERTIES_LABELS } from '../routes/paths';

/** Properties › Pipelines: delivery phases and the discover agent. Column agents live on each board (feature 026). */
export function PipelinesPage() {
  const { project } = useProjectContext();
  const navigate = useNavigate();
  const { tab: rawTab } = useParams();
  const tab = parsePipelinesTab(rawTab);
  useDocumentTitle(PROPERTIES_LABELS.pipelines, project.name);

  const base = projectSettingsPath(project.id, 'pipelines');
  if (rawTab !== undefined && rawTab !== tab) return <Navigate replace to={base} />;
  const tabs = (
    <RouteTabs
      label={PROPERTIES_LABELS.pipelines}
      panelId={PIPELINES_PANEL}
      active={tab}
      tabs={[
        { id: 'phases', label: 'Fases da entrega', to: base },
        { id: 'discover', label: 'Discover', to: projectSettingsPath(project.id, 'pipelines', 'discover') },
      ]}
    />
  );
  const onOpenAgents = () => void navigate(projectPath(project.id, 'agents'));
  // Phases are autosaved; discover keeps its draft and "Salvar pipeline".
  return tab === 'phases' ? (
    <DeliveryPhasesTab
      projectId={project.id}
      tabs={tabs}
      onOpenAgents={onOpenAgents}
      onGoToBoards={() => void navigate(projectSettingsPath(project.id, 'boards'))}
    />
  ) : (
    <PipelineSettings projectId={project.id} tab={tab} tabs={tabs} onOpenAgents={onOpenAgents} />
  );
}
