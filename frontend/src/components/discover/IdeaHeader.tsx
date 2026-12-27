import { ArrowLeft, Pencil } from 'lucide-react';
import { useEffect, useId, useLayoutEffect, useRef, type ClipboardEvent } from 'react';
import { useLocation } from 'react-router';
import { discoverBackPath } from '../../routes/paths';
import type { Idea } from '../../types/api';
import { Button, ErrorText, IconLink, Input, Muted, Notice, PageHeader, Row, Stack } from '../ui';
import { collapseTitleBreaks, MAX_IDEA_TITLE_LENGTH, normalizeIdeaTitle, titleLength } from './ideaState';
import { canEditTitle, type IdeaTitleEdit } from './useIdeaTitleEdit';

const EMPTY_TEXT = 'O título não pode ficar vazio.';

/** What the idea's editor sees about the title: the counter, and how far over the limit it is. */
function overBy(draft: string): number {
  return Math.max(0, titleLength(normalizeIdeaTitle(draft)) - MAX_IDEA_TITLE_LENGTH);
}

/** The inline form that replaces the title while it is edited: Enter saves, Esc cancels. */
function TitleForm({ edit }: { edit: IdeaTitleEdit }) {
  const counterId = useId();
  const problemId = useId();
  const input = useRef<HTMLInputElement>(null);
  // Where the caret goes once a paste has rewritten the draft.
  const caret = useRef<number | null>(null);
  const length = titleLength(normalizeIdeaTitle(edit.draft));
  const over = overBy(edit.draft);
  const canSave = edit.problem === null && !edit.saving;

  useEffect(() => input.current?.focus(), []);
  useLayoutEffect(() => {
    if (caret.current !== null) input.current?.setSelectionRange(caret.current, caret.current);
    caret.current = null;
  }, [edit.draft]);

  // A multiline paste becomes one line, the same rule the backend applies when it stores the title.
  const paste = (event: ClipboardEvent<HTMLInputElement>) => {
    const pasted = event.clipboardData.getData('text');
    if (!/[\r\n\t]/.test(pasted)) return;
    event.preventDefault();
    const target = event.currentTarget;
    const start = target.selectionStart ?? edit.draft.length;
    const end = target.selectionEnd ?? start;
    const text = collapseTitleBreaks(pasted);
    caret.current = start + text.length;
    edit.setDraft(edit.draft.slice(0, start) + text + edit.draft.slice(end));
  };

  const describedBy = edit.problem ? `${counterId} ${problemId}` : counterId;
  return (
    <Stack
      as="form"
      $gap={2}
      onSubmit={(e) => {
        e.preventDefault();
        if (canSave) edit.save();
      }}
    >
      <Input
        ref={input}
        type="text"
        aria-label="Título da ideia"
        aria-describedby={describedBy}
        aria-invalid={edit.problem !== null || undefined}
        value={edit.draft}
        readOnly={edit.saving}
        onChange={(e) => edit.setDraft(e.target.value)}
        onPaste={paste}
        onKeyDown={(e) => {
          if (e.key === 'Escape' && !edit.saving) {
            e.preventDefault();
            edit.cancel();
          }
        }}
      />
      <Muted id={counterId} data-testid="idea-title-counter">
        {length} / {MAX_IDEA_TITLE_LENGTH} caracteres
      </Muted>
      {edit.problem === 'empty' && (
        <ErrorText id={problemId} data-testid="idea-title-problem">
          {EMPTY_TEXT}
        </ErrorText>
      )}
      {edit.problem === 'too_long' && (
        <ErrorText id={problemId} data-testid="idea-title-problem">
          O título pode ter no máximo {MAX_IDEA_TITLE_LENGTH} caracteres: {over} a mais.
        </ErrorText>
      )}
      {edit.conflictTitle !== null && (
        <Notice $tone="warning" role="status" data-testid="idea-title-conflict">
          <Stack $gap={1}>
            <span>
              Outra pessoa alterou o título enquanto você editava. O título atual é “{edit.conflictTitle}”; seu
              rascunho foi mantido e salvar o substitui.
            </span>
          </Stack>
        </Notice>
      )}
      {edit.error && <ErrorText role="alert">{edit.error}</ErrorText>}
      <Row $justify="flex-end">
        <Button type="button" onClick={edit.cancel} disabled={edit.saving}>
          Cancelar
        </Button>
        <Button type="submit" $variant="primary" disabled={!canSave}>
          Salvar
        </Button>
      </Row>
    </Stack>
  );
}

/**
 * Back link to the ideas list and the idea's title, which can be renamed in place while the idea is open
 * (`awaiting` or `refining`); status and the other actions live in `IdeaSideCard`.
 */
export function IdeaHeader({ idea, edit }: { idea: Idea; edit: IdeaTitleEdit }) {
  const { state } = useLocation();
  const editButton = useRef<HTMLButtonElement>(null);
  const wasEditing = useRef(false);
  // The focus goes back to the action that opened the form when it closes (when the action is still there).
  useEffect(() => {
    if (wasEditing.current && !edit.editing) editButton.current?.focus();
    wasEditing.current = edit.editing;
  }, [edit.editing]);

  return (
    <>
      <PageHeader
        backLink={
          <IconLink $tone="muted" $size="sm" to={discoverBackPath(idea.project_id, state)}>
            <ArrowLeft size={12} aria-hidden /> Ideias
          </IconLink>
        }
        title={idea.title}
        editor={edit.editing ? <TitleForm edit={edit} /> : undefined}
        actions={
          canEditTitle(idea) &&
          !edit.editing && (
            <Button ref={editButton} type="button" $size="sm" aria-label="Editar título da ideia" onClick={edit.start}>
              <Pencil size={14} aria-hidden /> Editar título
            </Button>
          )
        }
      />
      {edit.lostDraft !== null && (
        <Notice
          $tone="warning"
          role="alert"
          data-testid="idea-title-lost"
          onDismiss={edit.dismissLost}
          dismissLabel="Dispensar aviso"
        >
          <Stack $gap={1}>
            <span>
              A ideia foi fechada ou descartada enquanto você editava o título: ele não pode mais ser alterado e o seu
              rascunho não foi salvo.
            </span>
            <span data-testid="idea-title-lost-draft">{edit.lostDraft}</span>
          </Stack>
        </Notice>
      )}
    </>
  );
}
