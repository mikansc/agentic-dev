import ReactMarkdown, { type Components } from 'react-markdown';
import remarkGfm from 'remark-gfm';
import type { ReactNode } from 'react';
import styled from 'styled-components';

const Root = styled.div`
  font-size: ${({ theme }) => theme.fontSize.base};
  line-height: 1.55;
  overflow-wrap: anywhere;
  > :first-child { margin-top: 0; }
  > :last-child { margin-bottom: 0; }
  h1, h2, h3, h4, h5, h6 { margin: 1em 0 0.4em; line-height: 1.3; }
  h1 { font-size: ${({ theme }) => theme.fontSize['2xl']}; }
  h2 { font-size: ${({ theme }) => theme.fontSize.xl}; }
  h3 { font-size: ${({ theme }) => theme.fontSize.lg}; }
  h4, h5, h6 { font-size: ${({ theme }) => theme.fontSize.base}; }
  p { margin: 0.5em 0; }
  ul, ol { margin: 0.5em 0; padding-left: 1.4em; }
  li + li { margin-top: ${({ theme }) => theme.space(0.5)}; }
  a { color: ${({ theme }) => theme.colors.primary}; }
  blockquote {
    margin: 0.5em 0;
    padding-left: ${({ theme }) => theme.space(3)};
    border-left: 3px solid ${({ theme }) => theme.colors.border};
    color: ${({ theme }) => theme.colors.textMuted};
  }
  code {
    font-family: ${({ theme }) => theme.font.mono};
    font-size: ${({ theme }) => theme.fontSize.sm};
    padding: ${({ theme }) => `${theme.space(0.25)} ${theme.space(1)}`};
    border-radius: 4px;
    background: ${({ theme }) => theme.colors.surfaceRaised};
  }
  pre {
    margin: 0.5em 0;
    padding: ${({ theme }) => `${theme.space(2.5)} ${theme.space(3)}`};
    overflow-x: auto;
    border-radius: ${({ theme }) => theme.radii.sm};
    background: ${({ theme }) => theme.colors.terminalBg};
    code { padding: 0; background: none; }
  }
  table { border-collapse: collapse; margin: 0.5em 0; display: block; overflow-x: auto; }
  th, td {
    border: 1px solid ${({ theme }) => theme.colors.border};
    padding: ${({ theme }) => `${theme.space(1)} ${theme.space(2)}`};
    text-align: left;
  }
  th { background: ${({ theme }) => theme.colors.surfaceRaised}; }
  hr { border: none; border-top: 1px solid ${({ theme }) => theme.colors.border}; margin: 1em 0; }
`;

/** Só estes destinos viram link no conteúdo não confiável; qualquer outro (relativo, `data:`) fica como texto. */
const SAFE_HREF = /^(https?:|mailto:)/i;

const LINK_REL = 'noopener noreferrer nofollow';

/** Link do conteúdo não confiável: nova aba, sem `opener`, sem `Referer` e sem sinal de reputação. */
function UntrustedLink({ href, children }: { href?: string; children?: ReactNode }) {
  if (href === undefined || !SAFE_HREF.test(href)) return <>{children}</>;
  return (
    <a href={href} target="_blank" rel={LINK_REL}>
      {children}
    </a>
  );
}

/** A imagem nunca é carregada: vira o link para o seu endereço, com o texto alternativo (ou o endereço) como rótulo. */
function UntrustedImage({ src, alt }: { src?: string | Blob; alt?: string }) {
  const href = typeof src === 'string' ? src : undefined;
  const label = alt?.trim() ? alt : (href ?? '');
  return <UntrustedLink href={href}>{label}</UntrustedLink>;
}

const UNTRUSTED_COMPONENTS: Components = { a: UntrustedLink, img: UntrustedImage };

interface MdNode {
  type: string;
  value?: string;
  children?: MdNode[];
}

/** Remark plugin: a single line break inside a paragraph becomes a hard break (`<br>`), as in plain text. */
function remarkPreserveBreaks() {
  const walk = (node: MdNode) => {
    if (!node.children) return;
    node.children = node.children.flatMap((child) => {
      if (child.type !== 'text' || !child.value?.includes('\n')) {
        walk(child);
        return [child];
      }
      return child.value.split('\n').flatMap((part, i): MdNode[] => {
        const text: MdNode[] = part === '' ? [] : [{ type: 'text', value: part }];
        return i === 0 ? text : [{ type: 'break' }, ...text];
      });
    });
  };
  return (tree: MdNode) => walk(tree);
}

/** `default` é o Markdown do agente; `untrusted` é o de um arquivo anexado por uma pessoa (links e imagens contidos). */
export type MarkdownVariant = 'default' | 'untrusted';

/**
 * Renders Markdown (GFM: tables, task lists) with the theme's typography. Raw HTML is never rendered.
 *
 * `variant="untrusted"` serve ao conteúdo que veio de fora, como um arquivo anexado: além de descartar o
 * HTML, nenhuma imagem é carregada (vira um link textual) e todo link abre em nova aba com
 * `noopener noreferrer nofollow`. Destinos que não são `http(s):` nem `mailto:` ficam como texto.
 */
export function Markdown({
  children,
  className,
  variant = 'default',
  preserveBreaks = false,
}: {
  children: string;
  className?: string;
  variant?: MarkdownVariant;
  /** Keeps single line breaks (`a\nb` shows on two lines): for text typed by a person, who expects the Enter to count. */
  preserveBreaks?: boolean;
}) {
  return (
    <Root className={className} data-testid="markdown">
      <ReactMarkdown
        remarkPlugins={preserveBreaks ? [remarkGfm, remarkPreserveBreaks] : [remarkGfm]}
        skipHtml
        components={variant === 'untrusted' ? UNTRUSTED_COMPONENTS : undefined}
      >
        {children}
      </ReactMarkdown>
    </Root>
  );
}
