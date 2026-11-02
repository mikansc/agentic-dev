import { Navigate, useNavigate, useParams } from 'react-router';
import { useProjectContext } from '../components/layout/ProjectLayout';
import { RouteTabs } from '../components/layout/RouteTabs';
import { PIPELINES_PANEL, PipelineSettings } from '../components/settings/PipelineSettings';
import { useDocumentTitle } from '../hooks/useDocumentTitle';
import { parsePipelinesTab, projectPath, projectSettingsPath, PROPERTIES_LABELS } from '../routes/paths';

/** Properties › Pipelines: the Discover, technical refinement and card generation agents. Column agents live on
 * each board (feature 026). */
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
        { id: 'discover', label: 'Discover', to: base },
        { id: 'technical', label: 'Refinamento técnico', to: projectSettingsPath(project.id, 'pipelines', 'technical') },
        {
          id: 'card_generation',
          label: 'Geração de cards',
          to: projectSettingsPath(project.id, 'pipelines', 'card_generation'),
        },
      ]}
    />
  );
  return (
    <PipelineSettings
      projectId={project.id}
      tab={tab}
      tabs={tabs}
      onOpenAgents={() => void navigate(projectPath(project.id, 'agents'))}
    />
  );
}
