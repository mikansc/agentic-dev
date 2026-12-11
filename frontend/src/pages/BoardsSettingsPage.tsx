import { Plus } from 'lucide-react';
import { useState } from 'react';
import { Link, useLocation, useNavigate } from 'react-router';
import styled from 'styled-components';
import { NewBoardDialog } from '../components/boards/NewBoardDialog';
import { useProjectContext } from '../components/layout/ProjectContext';
import { Badge, Button, ErrorText, Muted, Panel, Row, SectionHeader, Stack } from '../components/ui';
import { useBoards } from '../hooks/useBoards';
import { useDocumentTitle } from '../hooks/useDocumentTitle';
import { boardSettingsPath, PROPERTIES_LABELS } from '../routes/paths';
import { errorMessage } from '../services/api';

const List = styled.ul`
  list-style: none;
  margin: 0;
  padding: 0;
  display: flex;
  flex-direction: column;
  gap: 8px;
`;

const Item = styled(Link)`
  display: flex;
  flex-direction: column;
  gap: 4px;
  padding: 12px 14px;
  border: 1px solid ${({ theme }) => theme.colors.border};
  border-radius: ${({ theme }) => theme.radii.md};
  background: ${({ theme }) => theme.colors.surfaceRaised};
  color: ${({ theme }) => theme.colors.text};
  text-decoration: none;
  &:hover { border-color: ${({ theme }) => theme.colors.primary}; }
`;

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
    <Panel>
      <Stack $gap={3}>
        <SectionHeader
          title={PROPERTIES_LABELS.boards}
          description="Cada quadro tem suas colunas e os agentes de cada coluna. Os cards de um épico podem estar em qualquer quadro."
          actions={
            <Button $variant="primary" onClick={() => setCreating(true)}>
              <Plus size={14} /> Novo quadro
            </Button>
          }
        />
        {notFound && <Muted role="status">Quadro não encontrado.</Muted>}
        {boards.isLoading && <Muted>Carregando quadros…</Muted>}
        {boards.error && <ErrorText>{errorMessage(boards.error)}</ErrorText>}
        <List aria-label="Quadros do projeto">
          {boards.data?.map((board) => (
            <li key={board.id}>
              <Item to={boardSettingsPath(project.id, board.prefix)}>
                <Row>
                  <strong>{board.name}</strong>
                  <Badge $mono>{board.prefix}</Badge>
                  {board.is_default && <Badge $tone="primary">Padrão</Badge>}
                </Row>
                {board.description && <Muted>{board.description}</Muted>}
              </Item>
            </li>
          ))}
        </List>
        {creating && (
          <NewBoardDialog
            projectId={project.id}
            boards={boards.data ?? []}
            onClose={() => setCreating(false)}
            onCreated={(board) => void navigate(boardSettingsPath(project.id, board.prefix))}
          />
        )}
      </Stack>
    </Panel>
  );
}
