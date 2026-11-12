import { useProjectContext } from '../components/layout/ProjectLayout';
import { RunnerSetup } from '../components/projects/RunnerSetup';
import { useDocumentTitle } from '../hooks/useDocumentTitle';
import { SECTION_LABELS } from '../routes/paths';

export function RunnerPage() {
  const { project } = useProjectContext();
  useDocumentTitle(SECTION_LABELS.runner, project.name);
  return <RunnerSetup project={project} />;
}
