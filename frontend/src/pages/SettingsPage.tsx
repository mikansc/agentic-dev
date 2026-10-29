import { Navigate, useParams } from 'react-router';
import { useProjectContext } from '../components/layout/ProjectLayout';
import { RouteTabs, tabElementId, TabPanel } from '../components/layout/RouteTabs';
import { ProjectSettingsForm } from '../components/projects/ProjectSettingsForm';
import { ProjectUsagePanel } from '../components/usage/ProjectUsagePanel';
import { useDocumentTitle } from '../hooks/useDocumentTitle';
import { parseSettingsTab, projectPath, SECTION_LABELS, USAGE_LABEL } from '../routes/paths';

const SETTINGS_PANEL = 'settings-panel';

export function SettingsPage() {
  const { project } = useProjectContext();
  const { tab: rawTab } = useParams();
  const tab = parseSettingsTab(rawTab);
  useDocumentTitle(SECTION_LABELS.settings, project.name);

  // The general tab is the default and stays out of the URL: /settings/general and unknown tabs are sent to /settings.
  if (rawTab !== undefined && tab === 'general') return <Navigate replace to={projectPath(project.id, 'settings')} />;
  return (
    <>
      <RouteTabs
        label={SECTION_LABELS.settings}
        panelId={SETTINGS_PANEL}
        active={tab}
        tabs={[
          { id: 'general', label: 'Geral', to: projectPath(project.id, 'settings') },
          { id: 'usage', label: USAGE_LABEL, to: projectPath(project.id, 'settings', 'usage') },
        ]}
      />
      <TabPanel id={SETTINGS_PANEL} aria-labelledby={tabElementId(SETTINGS_PANEL, tab)}>
        {/* Hidden rather than unmounted, so switching to the usage tab keeps unsaved edits. */}
        <div hidden={tab !== 'general'}>
          <ProjectSettingsForm project={project} />
        </div>
        {tab === 'usage' && <ProjectUsagePanel projectId={project.id} />}
      </TabPanel>
    </>
  );
}
