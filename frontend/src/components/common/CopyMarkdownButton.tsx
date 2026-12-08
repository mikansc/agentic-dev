import { CopyButton, Row } from '../ui';

/** How long the "Copiado!" or error feedback stays visible. */
export { COPY_FEEDBACK_MS } from '../ui';

interface CopyMarkdownButtonProps {
  /** Raw markdown to copy, exactly as saved. */
  text: string;
  /** Accessible label; defaults to "Copiar markdown do PRD". */
  label?: string;
}

/** Copies raw markdown to the clipboard and briefly reports success or failure. */
export function CopyMarkdownButton({ text, label = 'Copiar markdown do PRD' }: CopyMarkdownButtonProps) {
  return (
    <Row>
      <CopyButton value={text} label="Copiar markdown" ariaLabel={label} />
    </Row>
  );
}
