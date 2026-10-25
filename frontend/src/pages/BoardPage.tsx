import { Board } from '../components/kanban/Board';
import { useProjectContext } from '../components/layout/ProjectLayout';
import { useDocumentTitle } from '../hooks/useDocumentTitle';
import { SECTION_LABELS } from '../routes/paths';

export function BoardPage() {
  const { project, openCard } = useProjectContext();
  useDocumentTitle(SECTION_LABELS.board, project.name);
  return <Board projectId={project.id} onOpenCard={openCard} />;
}
