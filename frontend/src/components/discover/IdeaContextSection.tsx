import { Paperclip } from 'lucide-react';
import { useEffect, useId, useRef, useState } from 'react';
import { createPortal } from 'react-dom';
import { useMediaQuery } from '../../hooks/useMediaQuery';
import { maxWidthQuery } from '../../styles/theme';
import type { Idea, IdeaFile } from '../../types/api';
import {
  Button,
  ConfirmDialog,
  Disclosure,
  ErrorText,
  Muted,
  Notice,
  PlainList,
  ProgressBar,
  Row,
  Stack,
  Text,
} from '../ui';
import { IdeaFileActions } from './IdeaFileActions';
import { IdeaFileViewerModal } from './IdeaFileViewerModal';
import { deleteUnavailableText, useIdeaFileDelete } from './useIdeaFileDelete';
import { formatBytes, formatCount } from './ideaContextFiles';
import { IdeaContextLinks } from './IdeaContextLinks';
import { useIdeaFileUpload } from './useIdeaFileUpload';

interface Props {
  idea: Idea;
  /** Receives the idea the backend answered with, to put it in the cache. */
  onIdeaChange: (next: Idea) => void;
}

const EMPTY_CONTEXT = 'Esta ideia não tem contexto anexado';
const SENSITIVE_WARNING =
  'Os arquivos anexados são enviados ao agente quando o refinamento começa e ficam visíveis a todas as pessoas do projeto. Não anexe senhas, tokens nem outros dados sensíveis.';

/**
 * The context of an idea in its side card: the Markdown files and the reference links attached to it, with how
 * much of each limit they use. While the idea is `awaiting` it also offers to attach files and links; afterwards
 * (started, closed or discarded) it is only for reading, and a part with nothing in it is left out. Below `lg`
 * the section folds into a disclosure, open while the idea awaits and closed after.
 */
export function IdeaContextSection({ idea, onIdeaChange }: Props) {
  const narrow = useMediaQuery(maxWidthQuery('lg'));
  const awaiting = idea.status === 'awaiting';
  const body = <ContextBody idea={idea} onIdeaChange={onIdeaChange} />;

  if (!narrow) {
    return (
      <Stack as="section" aria-label="Contexto" $gap={2} data-testid="idea-context">
        <Text as="h3" $size="base" $weight={600}>
          Contexto
        </Text>
        {body}
      </Stack>
    );
  }
  // `open` follows the stage: React only writes it when it changes, so the person's own toggle is kept until then.
  return (
    <Disclosure
      open={awaiting}
      $size="md"
      summary={`Contexto (${count(idea.context.files.length, 'arquivo', 'arquivos')}, ${count(idea.context.links.length, 'link', 'links')})`}
      data-testid="idea-context"
    >
      {body}
    </Disclosure>
  );
}

const count = (n: number, one: string, many: string) => `${n} ${n === 1 ? one : many}`;

function ContextBody({ idea, onIdeaChange }: Props) {
  const { files, links, limits } = idea.context;
  const awaiting = idea.status === 'awaiting';
  const upload = useIdeaFileUpload(idea, onIdeaChange);
  const input = useRef<HTMLInputElement>(null);
  const attachButton = useRef<HTMLButtonElement>(null);
  const warningId = useId();
  const [viewing, setViewing] = useState<IdeaFile | null>(null);
  const [deleting, setDeleting] = useState<IdeaFile | null>(null);
  const del = useIdeaFileDelete(idea, onIdeaChange);
  const deleteUnavailable = deleteUnavailableText(idea.status);
  // After a delete the item that opened the dialog is gone: the focus goes to what the person does next here.
  const focusAttach = useRef(false);

  useEffect(() => {
    if (deleting === null && focusAttach.current) {
      focusAttach.current = false;
      attachButton.current?.focus();
    }
  }, [deleting]);

  return (
    <Stack $gap={3}>
      {!awaiting && files.length === 0 && links.length === 0 && <Muted>{EMPTY_CONTEXT}</Muted>}
      {(awaiting || files.length > 0) && (
        <Stack $gap={2} as="section" aria-label="Arquivos">
          <Text as="h4" $size="md" $weight={600}>
            Arquivos
          </Text>
          {awaiting && (
            <Stack $gap={1} data-testid="context-usage">
              <Muted>
                {limits.files.used} de {limits.files.max} arquivos · {formatCount(limits.chars.used)} de{' '}
                {formatCount(limits.chars.max)} caracteres
              </Muted>
              <ProgressBar value={limits.chars.used} max={limits.chars.max} label="Caracteres usados do contexto" />
            </Stack>
          )}
          {files.length > 0 ? (
            <PlainList $gap={2} aria-label="Arquivos anexados">
              {files.map((file) => (
                <li key={file.id}>
                  <Row $justify="space-between" $wrap={false} $align="flex-start">
                    <Text $weight={600} $overflowWrap="anywhere" $flex={1}>
                      {file.name}
                    </Text>
                    <Muted $numeric>{formatBytes(file.byte_size)}</Muted>
                    <IdeaFileActions
                      file={file}
                      onView={setViewing}
                      onDelete={(target) => {
                        del.clearError();
                        setDeleting(target);
                      }}
                      deleteUnavailable={deleteUnavailable}
                    />
                  </Row>
                  <Muted>
                    {formatCount(file.char_count)} caracteres
                    {file.created_by && ` · ${file.created_by.github_login ?? file.created_by.email}`}
                  </Muted>
                </li>
              ))}
            </PlainList>
          ) : (
            <Muted>Nenhum arquivo anexado ainda.</Muted>
          )}
          {del.error && deleting === null && <ErrorText role="alert">{del.error}</ErrorText>}
          {awaiting && (
            <>
              <Muted id={warningId} data-testid="context-sensitive-warning">
                {SENSITIVE_WARNING}
              </Muted>
              <input
                ref={input}
                type="file"
                multiple
                hidden
                accept=".md,.markdown,text/markdown"
                aria-label="Arquivos Markdown"
                data-testid="context-file-input"
                onChange={(event) => {
                  const picked = Array.from(event.target.files ?? []);
                  // Clearing the input lets the same file be picked again after it was refused.
                  event.target.value = '';
                  if (picked.length > 0) upload.attach(picked);
                }}
              />
              <Row>
                <Button
                  ref={attachButton}
                  type="button"
                  onClick={() => input.current?.click()}
                  disabled={upload.attaching}
                  aria-describedby={warningId}
                >
                  <Paperclip size={14} aria-hidden /> {upload.attaching ? 'Anexando…' : 'Anexar arquivos'}
                </Button>
              </Row>
              {upload.error && <ErrorText role="alert">{upload.error}</ErrorText>}
              {upload.rejected.length > 0 && (
                <Notice
                  $tone="warning"
                  data-testid="context-rejected"
                  onDismiss={upload.dismissRejected}
                  dismissLabel="Dispensar aviso de arquivos recusados"
                >
                  <Stack $gap={1}>
                    <span>
                      {upload.rejected.length === 1 ? 'Um arquivo não foi anexado:' : 'Alguns arquivos não foram anexados:'}
                    </span>
                    <PlainList $gap={1}>
                      {upload.rejected.map((file, index) => (
                        <li key={`${file.name}-${index}`}>
                          <Text $weight={600} $overflowWrap="anywhere">
                            {file.name}
                          </Text>
                          : {file.message}
                        </li>
                      ))}
                    </PlainList>
                  </Stack>
                </Notice>
              )}
            </>
          )}
        </Stack>
      )}
      {(awaiting || links.length > 0) && <IdeaContextLinks idea={idea} onIdeaChange={onIdeaChange} />}
      {/* In the body, not in the side card: the card scrolls and sits in a sticky panel, which would trap the overlay. */}
      {viewing &&
        createPortal(
          <IdeaFileViewerModal ideaId={idea.id} file={viewing} onClose={() => setViewing(null)} />,
          document.body,
        )}
      {deleting &&
        createPortal(
          <ConfirmDialog
            title="Excluir arquivo"
            message={`Excluir ${deleting.name} do contexto? O espaço que ele ocupa nos limites é liberado.`}
            confirmLabel="Excluir"
            danger
            pending={del.removing}
            error={del.error}
            onConfirm={() =>
              del.remove(deleting, () => {
                focusAttach.current = true;
                setDeleting(null);
              })
            }
            onCancel={() => {
              // The alert outside the dialog is for a delete that settled (404/409), not for one the person dropped.
              del.clearError();
              setDeleting(null);
            }}
          />,
          document.body,
        )}
    </Stack>
  );
}
