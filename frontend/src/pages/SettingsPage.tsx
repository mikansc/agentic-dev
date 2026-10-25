import { useProjectContext } from '../components/layout/ProjectLayout';
import { ProjectSettingsForm } from '../components/projects/ProjectSettingsForm';
import { useDocumentTitle } from '../hooks/useDocumentTitle';
import { SECTION_LABELS } from '../routes/paths';

export function SettingsPage() {
  const { project } = useProjectContext();
  useDocumentTitle(SECTION_LABELS.settings, project.name);
  return <ProjectSettingsForm project={project} />;
}
