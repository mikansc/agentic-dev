import { useState } from 'react';
import type { Idea } from '../../types/api';
import { Button, ConfirmDialog, Markdown, Muted, Notice, PlainList, Stack, Text } from '../ui';
import { formatBytes } from './ideaContextFiles';

/** How much of the text the summary shows before the person asks for all of it. */
export const START_TEXT_EXCERPT = 280;

interface Props {
  /** The idea as the page holds it: after `idea_changed` the page reads it again and the summary follows. */
  idea: Idea;
  pending?: boolean;
  /** Why the start was refused, already worded: the idea stays awaiting and nothing changed. */
  error?: string | null;
  /** The text or the context changed while the dialog was open: the summary is the new one. */
  changed?: boolean;
  onConfirm: () => void;
  onCancel: () => void;
}

/**
 * The confirmation of **Iniciar refinamento**: what the agent will receive (the text, the files with name and
 * size, the links with title or address) and that none of it can change afterwards. Cancelling changes nothing.
 */
export function StartRefinementDialog({ idea, pending, error, changed, onConfirm, onCancel }: Props) {
  const [expanded, setExpanded] = useState(false);
  const { files, links } = idea.context;
  const text = idea.initial_text;
  const long = text.length > START_TEXT_EXCERPT;

  return (
    <ConfirmDialog
      title="Iniciar refinamento"
      message="O agente recebe o que está abaixo e começa a conversa. Depois de iniciar, o texto, os arquivos e os links não poderão ser alterados."
      confirmLabel="Iniciar refinamento"
      pending={pending}
      error={error}
      onConfirm={onConfirm}
      onCancel={onCancel}
    >
      <Stack $gap={3} data-testid="start-summary">
        {changed && (
          <Notice $tone="warning" role="status" data-testid="start-changed">
            A ideia foi alterada por outra pessoa. O resumo abaixo é o atual: confira e confirme de novo.
          </Notice>
        )}
        <Stack as="section" aria-label="Texto" $gap={1}>
          <Text $weight={600}>Texto</Text>
          <Stack data-testid="start-text">
            {long && !expanded ? (
              // The cut is by characters, so the excerpt is plain text: it could end inside a fence, link or bold.
              <Text as="div" $whiteSpace="pre-wrap" $overflowWrap="anywhere">
                {`${text.slice(0, START_TEXT_EXCERPT).trimEnd()}…`}
              </Text>
            ) : (
              <Markdown variant="untrusted" preserveBreaks>
                {text}
              </Markdown>
            )}
          </Stack>
          {long && (
            <Button type="button" $variant="ghost" aria-expanded={expanded} onClick={() => setExpanded(!expanded)}>
              {expanded ? 'Mostrar menos' : 'Mostrar o texto completo'}
            </Button>
          )}
        </Stack>
        <Stack as="section" aria-label="Arquivos" $gap={1}>
          <Text $weight={600}>Arquivos ({files.length})</Text>
          {files.length === 0 ? (
            <Muted>Nenhum arquivo anexado.</Muted>
          ) : (
            <PlainList $gap={1} aria-label="Arquivos que serão enviados">
              {files.map((file) => (
                <li key={file.id}>
                  <Text $overflowWrap="anywhere">{file.name}</Text> <Muted as="span">{formatBytes(file.byte_size)}</Muted>
                </li>
              ))}
            </PlainList>
          )}
        </Stack>
        <Stack as="section" aria-label="Links" $gap={1}>
          <Text $weight={600}>Links ({links.length})</Text>
          {links.length === 0 ? (
            <Muted>Nenhum link anexado.</Muted>
          ) : (
            <PlainList $gap={1} aria-label="Links que serão enviados">
              {links.map((link) => (
                <li key={link.id}>
                  <Text $overflowWrap="anywhere">{link.title ?? link.url}</Text>
                </li>
              ))}
            </PlainList>
          )}
        </Stack>
      </Stack>
    </ConfirmDialog>
  );
}
