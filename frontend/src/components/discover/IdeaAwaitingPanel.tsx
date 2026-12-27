import { Pencil, Play } from 'lucide-react';
import type { Idea } from '../../types/api';
import { Button, ErrorText, Label, Markdown, Muted, Notice, Panel, Row, SectionHeader, Stack, TextArea } from '../ui';
import { MAX_IDEA_LENGTH, START_BLOCK_TEXT, type StartBlock } from './ideaState';
import type { IdeaTextEdit } from './useIdeaTextEdit';

interface Props {
  idea: Idea;
  edit: IdeaTextEdit;
  /** The message of the last failed save, already worded by the page. */
  error?: string | null;
  /** Opens the confirmation of **Iniciar refinamento**, the only way the agent is called. */
  onStart: () => void;
  /** Why the start is unavailable now, or null when it is available. */
  startBlock?: StartBlock | null;
}

const START_BLOCK_ID = 'idea-panel-start-unavailable';

/** What the idea's author registered, read-only: rendered as untrusted Markdown (no HTML, no images). */
function IdeaText({ children }: { children: string }) {
  return (
    <Stack data-testid="idea-initial-text">
      <Markdown variant="untrusted" preserveBreaks>{children}</Markdown>
    </Stack>
  );
}

/**
 * Shown where the panel was when the idea left `awaiting` during an edit (the refinement started, or someone
 * discarded it): the text is read-only now, and the draft that was never saved stays readable.
 */
export function IdeaEditLostNotice({ idea, edit }: { idea: Idea; edit: IdeaTextEdit }) {
  if (edit.lostDraft === null) return null;
  const showDraft = edit.lostDraft.trim() !== '' && edit.lostDraft.trim() !== idea.initial_text;
  return (
    <Notice
      $tone="warning"
      role="status"
      data-testid="idea-edit-lost"
      onDismiss={edit.dismissLost}
      dismissLabel="Dispensar aviso"
    >
      <Stack $gap={2}>
        <span>
          A ideia saiu de Aguardando refinamento enquanto você editava: o texto não pode mais ser alterado e o seu
          rascunho não foi salvo.
        </span>
        {showDraft && (
          <Stack data-testid="idea-lost-draft">
            <Markdown variant="untrusted" preserveBreaks>{edit.lostDraft}</Markdown>
          </Stack>
        )}
      </Stack>
    </Notice>
  );
}

/**
 * The registered text of an idea that never reached the agent (`awaiting`, or discarded before starting), with
 * the inline edit and the next step. Once the refinement starts the text is the first message of the chat.
 */
export function IdeaAwaitingPanel({ idea, edit, error, onStart, startBlock = null }: Props) {
  const awaiting = idea.status === 'awaiting';
  const length = edit.draft.trim().length;
  const overLimit = length > MAX_IDEA_LENGTH;
  const canSave = length > 0 && !overLimit && !edit.saving;

  return (
    <Panel $gap={3} aria-label="Texto da ideia">
      <SectionHeader
        level={3}
        title="Texto da ideia"
        actions={
          awaiting &&
          !edit.editing && (
            <Button type="button" onClick={edit.start}>
              <Pencil size={14} aria-hidden /> Editar
            </Button>
          )
        }
      />
      {edit.editing ? (
        <Stack
          as="form"
          $gap={3}
          onSubmit={(e) => {
            e.preventDefault();
            if (canSave) edit.save();
          }}
        >
          <Notice $tone="info" role="status" data-testid="idea-title-detached">
            O título não acompanha mais o texto. Para mudá-lo, use Editar título no topo da tela.
          </Notice>
          {edit.conflictText !== null && (
            <Notice $tone="warning" role="status" data-testid="idea-conflict">
              <Stack $gap={2}>
                <span>
                  Outra pessoa alterou o texto enquanto você editava. Este é o texto atual; seu rascunho foi mantido e
                  salvar o substitui.
                </span>
                <IdeaText>{edit.conflictText}</IdeaText>
              </Stack>
            </Notice>
          )}
          {edit.moved && (
            <Notice $tone="info" role="status" data-testid="idea-moved">
              A ideia mudou enquanto você salvava, mas o texto continua o mesmo. Seu rascunho foi mantido: salve de novo.
            </Notice>
          )}
          <Label>
            Texto da ideia
            <TextArea
              $mono={false}
              rows={8}
              value={edit.draft}
              readOnly={edit.saving}
              onChange={(e) => edit.setDraft(e.target.value)}
              aria-invalid={overLimit || undefined}
            />
          </Label>
          <Muted data-testid="idea-text-counter">
            {length.toLocaleString('pt-BR')} / {MAX_IDEA_LENGTH.toLocaleString('pt-BR')} caracteres
          </Muted>
          {overLimit && <ErrorText>O texto passa de {MAX_IDEA_LENGTH.toLocaleString('pt-BR')} caracteres.</ErrorText>}
          {error && <ErrorText role="alert">{error}</ErrorText>}
          <Row $justify="flex-end">
            <Button type="button" onClick={edit.cancel} disabled={edit.saving}>
              Cancelar
            </Button>
            <Button type="submit" $variant="primary" disabled={!canSave}>
              Salvar
            </Button>
          </Row>
        </Stack>
      ) : (
        <IdeaText>{idea.initial_text}</IdeaText>
      )}
      {awaiting && (
        <Notice $tone="warning" role="status" data-testid="awaiting-guidance">
          Ideia registrada, aguardando refinamento: o agente ainda não foi acionado. Revise o texto e o contexto e,
          quando estiver pronto, inicie o refinamento para conversar com o agente; se não for seguir com ela, descarte
          a ideia.
        </Notice>
      )}
      {awaiting && (
        <Stack $gap={2}>
          <Row>
            <Button
              type="button"
              $variant="primary"
              onClick={onStart}
              disabled={startBlock !== null}
              aria-describedby={startBlock ? START_BLOCK_ID : undefined}
            >
              <Play size={14} aria-hidden /> Iniciar refinamento
            </Button>
          </Row>
          {startBlock && (
            <Muted id={START_BLOCK_ID} data-testid="start-unavailable">
              {START_BLOCK_TEXT[startBlock]}
            </Muted>
          )}
        </Stack>
      )}
    </Panel>
  );
}
