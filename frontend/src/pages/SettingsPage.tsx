import { useProjectContext } from '../components/layout/ProjectContext';
import { ProjectSettingsForm } from '../components/projects/ProjectSettingsForm';
import { ProjectUsagePanel } from '../components/usage/ProjectUsagePanel';
import { useDocumentTitle } from '../hooks/useDocumentTitle';
import { PROPERTIES_LABELS } from '../routes/paths';

/** Properties › Geral or › Consumo: each a page of the properties sidebar (feature 026). */
export function SettingsPage({ page }: { page: 'general' | 'usage' }) {
  const { project } = useProjectContext();
  useDocumentTitle(PROPERTIES_LABELS[page], project.name);
  return page === 'general' ? <ProjectSettingsForm project={project} /> : <ProjectUsagePanel projectId={project.id} />;
}
