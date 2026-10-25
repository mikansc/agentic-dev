import { AgentCatalog } from '../components/agents/AgentCatalog';
import { useProjectContext } from '../components/layout/ProjectLayout';
import { useDocumentTitle } from '../hooks/useDocumentTitle';
import { SECTION_LABELS } from '../routes/paths';

export function AgentsPage() {
  const { project } = useProjectContext();
  useDocumentTitle(SECTION_LABELS.agents, project.name);
  return <AgentCatalog projectId={project.id} />;
}
