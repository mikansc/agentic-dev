import { useState, type FormEvent, type KeyboardEvent } from 'react';
import { NOTE_TEXT_MAX, type NoteCreate, type Project } from '../../types/api';
import { Button, ErrorText, Label, Muted, Panel, Row, Select, Stack, TextArea } from '../ui';

interface NoteCaptureFormProps {
  projects: Project[];
  defaultProjectId?: string;
  onCreate: (payload: NoteCreate) => Promise<unknown>;
  isSubmitting: boolean;
  errorMessage?: string | null;
}

export function validateNoteText(raw: string): { valid: true; text: string } | { valid: false; error: string } {
  const text = raw.trim();
  if (!text) {
    return { valid: false, error: 'Escreva o texto da nota antes de salvar.' };
  }
  if (text.length > NOTE_TEXT_MAX) {
    return {
      valid: false,
      error: `A nota deve ter no máximo ${NOTE_TEXT_MAX.toLocaleString('pt-BR')} caracteres.`,
    };
  }
  return { valid: true, text };
}

export function NoteCaptureForm({
  projects,
  defaultProjectId,
  onCreate,
  isSubmitting,
  errorMessage,
}: NoteCaptureFormProps) {
  const [text, setText] = useState('');
  const [projectId, setProjectId] = useState(defaultProjectId ?? '');
  const [validationError, setValidationError] = useState<string | null>(null);

  async function submit() {
    const result = validateNoteText(text);
    if (!result.valid) {
      setValidationError(result.error);
      return;
    }
    setValidationError(null);
    try {
      await onCreate({
        text: result.text,
        project_id: projectId || null,
      });
      setText('');
    } catch {
      // O erro já é exibido via `errorMessage`; preserva o rascunho para uma nova tentativa.
    }
  }

  function handleSubmit(event: FormEvent) {
    event.preventDefault();
    void submit();
  }

  function handleKeyDown(event: KeyboardEvent<HTMLTextAreaElement>) {
    if ((event.metaKey || event.ctrlKey) && event.key === 'Enter') {
      event.preventDefault();
      void submit();
    }
  }

  const shownError = validationError ?? errorMessage ?? null;
  const trimmedLength = text.trim().length;

  return (
    <Panel>
      <form onSubmit={handleSubmit} noValidate>
        <Stack $gap={3}>
          <Stack $gap={1}>
            <Label htmlFor="note-capture-text">Nova nota</Label>
            <TextArea
              id="note-capture-text"
              rows={3}
              placeholder="Anote uma ideia, decisão ou lembrete rápido…"
              value={text}
              onChange={(event) => {
                setText(event.target.value);
                if (validationError) setValidationError(null);
              }}
              onKeyDown={handleKeyDown}
              disabled={isSubmitting}
              aria-invalid={Boolean(shownError)}
            />
          </Stack>

          <Row $justify="space-between" $gap={3}>
            <Row $gap={2}>
              <Label htmlFor="note-capture-project">Projeto</Label>
              <Select
                id="note-capture-project"
                value={projectId}
                onChange={(event) => setProjectId(event.target.value)}
                disabled={isSubmitting}
              >
                <option value="">Sem projeto</option>
                {projects.map((project) => (
                  <option key={project.id} value={project.id}>
                    {project.name}
                  </option>
                ))}
              </Select>
            </Row>

            <Row $gap={3}>
              <Muted>
                {trimmedLength.toLocaleString('pt-BR')} / {NOTE_TEXT_MAX.toLocaleString('pt-BR')}
              </Muted>
              <Button type="submit" $variant="primary" disabled={isSubmitting}>
                {isSubmitting ? 'Salvando…' : 'Salvar nota'}
              </Button>
            </Row>
          </Row>

          {shownError && <ErrorText role="alert">{shownError}</ErrorText>}
        </Stack>
      </form>
    </Panel>
  );
}
