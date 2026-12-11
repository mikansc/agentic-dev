import { AgentCatalog } from '../components/agents/AgentCatalog';
import { useProjectContext } from '../components/layout/ProjectContext';
import { useDocumentTitle } from '../hooks/useDocumentTitle';
import { PROPERTIES_LABELS } from '../routes/paths';

export function AgentsPage() {
  const { project } = useProjectContext();
  useDocumentTitle(PROPERTIES_LABELS.agents, project.name);
  return <AgentCatalog projectId={project.id} />;
}
