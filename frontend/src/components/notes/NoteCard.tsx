import { useState, type FormEvent } from 'react';
import type { NotesView } from '../../services/preferences';
import { NOTE_TEXT_MAX, type Note, type NoteUpdate, type Project } from '../../types/api';
import { Badge, Button, ErrorText, InsetCard, Label, Muted, Row, Select, Stack, Text, TextArea } from '../ui';
import { validateNoteText } from './NoteCaptureForm';

interface NoteCardProps {
  note: Note;
  projects: Project[];
  projectName?: string;
  isBusy: boolean;
  view?: NotesView;
  onUpdate: (noteId: string, body: NoteUpdate) => Promise<boolean>;
  onArchive: (noteId: string) => Promise<unknown>;
  onReopen: (noteId: string) => Promise<unknown>;
}

export function NoteCard({
  note,
  projects,
  projectName,
  isBusy,
  view = 'list',
  onUpdate,
  onArchive,
  onReopen,
}: NoteCardProps) {
  const [editing, setEditing] = useState(false);
  const [draftText, setDraftText] = useState(note.text);
  const [draftProjectId, setDraftProjectId] = useState(note.project_id ?? '');
  const [validationError, setValidationError] = useState<string | null>(null);

  function startEditing() {
    setDraftText(note.text);
    setDraftProjectId(note.project_id ?? '');
    setValidationError(null);
    setEditing(true);
  }

  function cancelEditing() {
    setValidationError(null);
    setEditing(false);
  }

  async function handleSave(event: FormEvent) {
    event.preventDefault();
    const result = validateNoteText(draftText);
    if (!result.valid) {
      setValidationError(result.error);
      return;
    }
    setValidationError(null);
    const saved = await onUpdate(note.id, {
      text: result.text,
      project_id: draftProjectId || null,
    });
    if (saved) {
      setEditing(false);
    }
  }

  const formattedDate = new Date(note.updated_at).toLocaleString('pt-BR', {
    dateStyle: 'short',
    timeStyle: 'short',
  });

  return (
    <InsetCard as="li" data-view={view}>
      {editing ? (
        <form onSubmit={(event) => void handleSave(event)} noValidate>
          <Stack $gap={3}>
            <Stack $gap={1}>
              <Label htmlFor={`note-edit-text-${note.id}`}>Texto da nota</Label>
              <TextArea
                id={`note-edit-text-${note.id}`}
                aria-label="Editar texto da nota"
                rows={4}
                value={draftText}
                onChange={(event) => {
                  setDraftText(event.target.value);
                  if (validationError) setValidationError(null);
                }}
                disabled={isBusy}
                aria-invalid={Boolean(validationError)}
              />
            </Stack>

            <Row $justify="space-between" $gap={3}>
              <Row $gap={2}>
                <Label htmlFor={`note-edit-project-${note.id}`}>Projeto</Label>
                <Select
                  id={`note-edit-project-${note.id}`}
                  aria-label="Editar projeto da nota"
                  value={draftProjectId}
                  onChange={(event) => setDraftProjectId(event.target.value)}
                  disabled={isBusy}
                >
                  <option value="">Sem projeto</option>
                  {projects.map((project) => (
                    <option key={project.id} value={project.id}>
                      {project.name}
                    </option>
                  ))}
                </Select>
              </Row>

              <Row $gap={2}>
                <Muted>
                  {draftText.trim().length.toLocaleString('pt-BR')} / {NOTE_TEXT_MAX.toLocaleString('pt-BR')}
                </Muted>
                <Button type="button" $size="sm" $variant="ghost" onClick={cancelEditing} disabled={isBusy}>
                  Cancelar
                </Button>
                <Button type="submit" $size="sm" $variant="primary" disabled={isBusy}>
                  {isBusy ? 'Salvando…' : 'Salvar'}
                </Button>
              </Row>
            </Row>

            {validationError && <ErrorText role="alert">{validationError}</ErrorText>}
          </Stack>
        </form>
      ) : (
        <Stack $gap={2}>
          <Row $justify="space-between" $gap={2}>
            <Row $gap={2}>
              <Badge $tone={projectName ? 'primary' : 'neutral'}>{projectName ?? 'Sem projeto'}</Badge>
              {note.status === 'archived' && <Badge $tone="warning">Arquivada</Badge>}
              <Muted>{formattedDate}</Muted>
            </Row>

            <Row $gap={1}>
              <Button type="button" $size="sm" $variant="ghost" onClick={startEditing} disabled={isBusy}>
                Editar
              </Button>
              {note.status === 'active' ? (
                <Button
                  type="button"
                  $size="sm"
                  $variant="ghost"
                  onClick={() => void onArchive(note.id)}
                  disabled={isBusy}
                >
                  Arquivar
                </Button>
              ) : (
                <Button
                  type="button"
                  $size="sm"
                  $variant="ghost"
                  onClick={() => void onReopen(note.id)}
                  disabled={isBusy}
                >
                  Reabrir
                </Button>
              )}
            </Row>
          </Row>

          <Text as="p" $size="md" $whiteSpace="pre-wrap" $overflowWrap="break-word">
            {note.text}
          </Text>
        </Stack>
      )}
    </InsetCard>
  );
}
