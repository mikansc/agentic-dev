import { Navigate, useNavigate, useParams } from 'react-router';
import { DeliveriesView } from '../components/delivery/DeliveriesView';
import { useProjectContext } from '../components/layout/ProjectLayout';
import { RouteTabs, TabPanel, tabElementId } from '../components/layout/RouteTabs';
import { useDocumentTitle } from '../hooks/useDocumentTitle';
import { parseDeliveriesTab, projectPath, SECTION_LABELS } from '../routes/paths';

const PANEL = 'deliveries-panel';

export function DeliveriesPage() {
  const { project, openCard } = useProjectContext();
  const navigate = useNavigate();
  const { tab: rawTab } = useParams();
  const tab = parseDeliveriesTab(rawTab);
  useDocumentTitle(SECTION_LABELS.deliveries, project.name);

  if (rawTab !== undefined && rawTab !== tab) return <Navigate replace to={projectPath(project.id, 'deliveries')} />;
  return (
    <>
      <RouteTabs
        label="Entregas"
        panelId={PANEL}
        active={tab}
        tabs={[
          { id: 'active', label: 'Ativas', to: projectPath(project.id, 'deliveries') },
          { id: 'archive', label: 'Arquivo', to: projectPath(project.id, 'deliveries', 'archive') },
        ]}
      />
      <TabPanel id={PANEL} aria-labelledby={tabElementId(PANEL, tab)}>
        <DeliveriesView
          projectId={project.id}
          tab={tab}
          onShowActive={() => void navigate(projectPath(project.id, 'deliveries'))}
          onOpenCard={openCard}
        />
      </TabPanel>
    </>
  );
}
