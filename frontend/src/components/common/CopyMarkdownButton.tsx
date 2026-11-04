import { Check, Copy } from 'lucide-react';
import { useEffect, useRef, useState } from 'react';
import styled from 'styled-components';
import { Button, ErrorText, Row } from '../../styles/ui';

/** Announced to screen readers; the button itself already shows the text. */
const VisuallyHidden = styled.span`
  position: absolute;
  width: 1px;
  height: 1px;
  overflow: hidden;
  clip: rect(0 0 0 0);
  white-space: nowrap;
`;

/** How long the "Copiado!" or error feedback stays visible. */
export const COPY_FEEDBACK_MS = 2000;

interface CopyMarkdownButtonProps {
  /** Raw markdown to copy, exactly as saved. */
  text: string;
  /** Accessible label; defaults to "Copiar markdown do PRD". */
  label?: string;
}

/** Copies raw markdown to the clipboard and briefly reports success or failure. */
export function CopyMarkdownButton({ text, label = 'Copiar markdown do PRD' }: CopyMarkdownButtonProps) {
  const [state, setState] = useState<'idle' | 'copied' | 'error'>('idle');
  const timer = useRef<ReturnType<typeof setTimeout> | null>(null);

  useEffect(
    () => () => {
      if (timer.current) clearTimeout(timer.current);
    },
    [],
  );

  async function copy() {
    if (timer.current) clearTimeout(timer.current);
    let next: 'copied' | 'error' = 'error';
    if (navigator.clipboard?.writeText) {
      try {
        await navigator.clipboard.writeText(text);
        next = 'copied';
      } catch {
        next = 'error';
      }
    }
    setState(next);
    timer.current = setTimeout(() => setState('idle'), COPY_FEEDBACK_MS);
  }

  return (
    <Row>
      <Button type="button" aria-label={label} onClick={copy}>
        {state === 'copied' ? (
          <>
            <Check size={14} /> Copiado!
          </>
        ) : (
          <>
            <Copy size={14} /> Copiar markdown
          </>
        )}
      </Button>
      {state === 'copied' && <VisuallyHidden role="status">Copiado!</VisuallyHidden>}
      {state === 'error' && <ErrorText role="status">Não foi possível copiar. Copie o texto manualmente.</ErrorText>}
    </Row>
  );
}
