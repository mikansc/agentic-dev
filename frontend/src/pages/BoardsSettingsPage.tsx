import { Plus } from 'lucide-react';
import { useState } from 'react';
import { Link, useLocation, useNavigate } from 'react-router';
import { NewBoardDialog } from '../components/boards/NewBoardDialog';
import { useProjectContext } from '../components/layout/ProjectContext';
import {
  Badge,
  Button,
  ErrorText,
  InsetCard,
  LoadingState,
  Muted,
  Notice,
  Panel,
  PlainList,
  Row,
  SectionHeader,
} from '../components/ui';
import { useBoards } from '../hooks/useBoards';
import { useDocumentTitle } from '../hooks/useDocumentTitle';
import { boardSettingsPath, PROPERTIES_LABELS } from '../routes/paths';
import { errorMessage } from '../services/api';

/** Notice left by the edit page when its prefix does not match a board. */
export interface BoardsLocationState {
  notFound?: boolean;
}

/** Properties › Quadros Kanban: the project's boards, the default first (feature 026, FR-031). */
export function BoardsSettingsPage() {
  const { project } = useProjectContext();
  const navigate = useNavigate();
  const location = useLocation();
  const boards = useBoards(project.id);
  const [creating, setCreating] = useState(false);
  useDocumentTitle(PROPERTIES_LABELS.boards, project.name);
  const notFound = (location.state as BoardsLocationState | null)?.notFound;

  return (
    <Panel $gap={3}>
      <SectionHeader
        title={PROPERTIES_LABELS.boards}
        description="Cada quadro tem suas colunas e os agentes de cada coluna. Os cards de um épico podem estar em qualquer quadro."
        actions={
          <Button $variant="primary" onClick={() => setCreating(true)}>
            <Plus size={14} /> Novo quadro
          </Button>
        }
      />
      {notFound && (
        <Notice $tone="warning" role="status">
          Quadro não encontrado.
        </Notice>
      )}
      {boards.isLoading && <LoadingState label="Carregando quadros…" role="status" />}
      {boards.error && <ErrorText role="alert">{errorMessage(boards.error)}</ErrorText>}
      <PlainList $gap={2} aria-label="Quadros do projeto">
        {boards.data?.map((board) => {
          const defaultRepo = project.repositories.find(
            (repo) => repo.id === board.default_repository_id && repo.unlinked_at == null,
          );
          return (
            <li key={board.id}>
              <InsetCard as={Link} $interactive to={boardSettingsPath(project.id, board.prefix)}>
                <Row>
                  <strong>{board.name}</strong>
                  <Badge $mono>{board.prefix}</Badge>
                  {board.is_default && <Badge $tone="primary">Padrão</Badge>}
                  {defaultRepo && <Badge>{defaultRepo.label}</Badge>}
                </Row>
                {board.description && <Muted>{board.description}</Muted>}
              </InsetCard>
            </li>
          );
        })}
      </PlainList>
      {creating && (
        <NewBoardDialog
          projectId={project.id}
          boards={boards.data ?? []}
          onClose={() => setCreating(false)}
          onCreated={(board) => void navigate(boardSettingsPath(project.id, board.prefix))}
        />
      )}
    </Panel>
  );
}
