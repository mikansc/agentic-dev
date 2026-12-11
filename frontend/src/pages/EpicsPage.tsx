import { EpicsView } from '../components/epic/EpicsView';
import { useProjectContext } from '../components/layout/ProjectContext';
import { RouteTabs, TabPanel, tabElementId } from '../components/layout/RouteTabs';
import { useDocumentTitle } from '../hooks/useDocumentTitle';
import { projectPath, SECTION_LABELS, type EpicsTab } from '../routes/paths';

const PANEL = 'epics-panel';

/** The project's epics (feature 029): Ativos and Arquivo. */
export function EpicsPage({ tab }: { tab: EpicsTab }) {
  const { project } = useProjectContext();
  useDocumentTitle(SECTION_LABELS.epics, project.name);
  return (
    <>
      <RouteTabs
        label={SECTION_LABELS.epics}
        panelId={PANEL}
        active={tab}
        tabs={[
          { id: 'active', label: 'Ativos', to: projectPath(project.id, 'epics') },
          { id: 'archive', label: 'Arquivo', to: projectPath(project.id, 'epics', 'archive') },
        ]}
      />
      <TabPanel id={PANEL} aria-labelledby={tabElementId(PANEL, tab)}>
        <EpicsView projectId={project.id} tab={tab} />
      </TabPanel>
    </>
  );
}
