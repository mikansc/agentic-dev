import { Plus } from 'lucide-react';
import { useState } from 'react';
import { Board } from '../components/kanban/Board';
import { CardFormDialog } from '../components/kanban/CardFormDialog';
import { useProjectContext } from '../components/layout/ProjectLayout';
import { useDocumentTitle } from '../hooks/useDocumentTitle';
import { SECTION_LABELS } from '../routes/paths';
import { Button, Muted, Row } from '../styles/ui';

export function BoardPage() {
  const { project, openCard } = useProjectContext();
  const [creating, setCreating] = useState(false);
  useDocumentTitle(SECTION_LABELS.board, project.name);
  return (
    <>
      <Row $justify="space-between" style={{ marginBottom: 12 }}>
        <Muted>
          Acompanhe os cards do projeto por coluna. Mover um card dispara os agentes da coluna de destino.
        </Muted>
        <Button $variant="primary" onClick={() => setCreating(true)}>
          <Plus size={14} /> Novo card
        </Button>
      </Row>
      <Board projectId={project.id} onOpenCard={openCard} />
      {creating && <CardFormDialog projectId={project.id} onClose={() => setCreating(false)} />}
    </>
  );
}
