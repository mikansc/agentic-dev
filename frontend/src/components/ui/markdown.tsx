import ReactMarkdown from 'react-markdown';
import remarkGfm from 'remark-gfm';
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

/** Renders agent Markdown (GFM: tables, task lists) with the theme's typography. Raw HTML is never rendered. */
export function Markdown({ children, className }: { children: string; className?: string }) {
  return (
    <Root className={className} data-testid="markdown">
      <ReactMarkdown remarkPlugins={[remarkGfm]} skipHtml>
        {children}
      </ReactMarkdown>
    </Root>
  );
}
