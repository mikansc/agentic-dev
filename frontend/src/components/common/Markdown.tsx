import ReactMarkdown from 'react-markdown';
import remarkGfm from 'remark-gfm';
import styled from 'styled-components';

const Root = styled.div`
  font-size: 14px;
  line-height: 1.55;
  overflow-wrap: anywhere;
  > :first-child { margin-top: 0; }
  > :last-child { margin-bottom: 0; }
  h1, h2, h3, h4, h5, h6 { margin: 1em 0 0.4em; line-height: 1.3; }
  h1 { font-size: 20px; }
  h2 { font-size: 17px; }
  h3 { font-size: 15px; }
  h4, h5, h6 { font-size: 14px; }
  p { margin: 0.5em 0; }
  ul, ol { margin: 0.5em 0; padding-left: 1.4em; }
  li + li { margin-top: 2px; }
  a { color: ${({ theme }) => theme.colors.primary}; }
  blockquote {
    margin: 0.5em 0;
    padding-left: 12px;
    border-left: 3px solid ${({ theme }) => theme.colors.border};
    color: ${({ theme }) => theme.colors.textMuted};
  }
  code {
    font-family: ${({ theme }) => theme.font.mono};
    font-size: 12.5px;
    padding: 1px 4px;
    border-radius: 4px;
    background: ${({ theme }) => theme.colors.surfaceRaised};
  }
  pre {
    margin: 0.5em 0;
    padding: 10px 12px;
    overflow-x: auto;
    border-radius: ${({ theme }) => theme.radii.sm};
    background: ${({ theme }) => theme.colors.terminalBg};
    code { padding: 0; background: none; }
  }
  table { border-collapse: collapse; margin: 0.5em 0; display: block; overflow-x: auto; }
  th, td { border: 1px solid ${({ theme }) => theme.colors.border}; padding: 4px 8px; text-align: left; }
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
