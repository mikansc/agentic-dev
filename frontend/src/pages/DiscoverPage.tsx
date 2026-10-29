import { IdeaComposer } from '../components/discover/IdeaComposer';
import { IdeaList } from '../components/discover/IdeaList';
import { useProjectContext } from '../components/layout/ProjectLayout';
import { useDocumentTitle } from '../hooks/useDocumentTitle';
import { SECTION_LABELS } from '../routes/paths';

/** Discover: describe an idea and refine it with the agent; the ideas already started are listed below. */
export function DiscoverPage() {
  const { project } = useProjectContext();
  useDocumentTitle(SECTION_LABELS.discover, project.name);
  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 16, maxWidth: 900 }}>
      <IdeaComposer projectId={project.id} />
      <IdeaList projectId={project.id} />
    </div>
  );
}
