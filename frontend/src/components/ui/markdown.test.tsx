import { render, screen, within } from '@testing-library/react';
import { ThemeProvider } from 'styled-components';
import { theme } from '../../styles/theme';
import { Markdown } from './markdown';

function renderMarkdown(content: string, className?: string) {
  return render(
    <ThemeProvider theme={theme}>
      <Markdown className={className}>{content}</Markdown>
    </ThemeProvider>,
  );
}

describe('Markdown', () => {
  it('joins single line breaks by default and keeps them as <br> with preserveBreaks', () => {
    const { container, unmount } = renderMarkdown('a\nb');
    expect(container.querySelector('br')).toBeNull();
    unmount();
    const { container: kept } = render(
      <ThemeProvider theme={theme}>
        <Markdown preserveBreaks>{'a\nb\n\n```\nx\ny\n```'}</Markdown>
      </ThemeProvider>,
    );
    const p = kept.querySelector('p')!;
    expect(p.querySelectorAll('br')).toHaveLength(1);
    expect(kept.querySelectorAll('br')).toHaveLength(1);
  });

  it('renders GFM tables', () => {
    const content = [
      '| Card | Status |',
      '| --- | --- |',
      '| Card A | Feito |',
      '| Card B | Pendente |',
    ].join('\n');

    renderMarkdown(content);

    const table = screen.getByRole('table');
    expect(within(table).getAllByRole('columnheader')).toHaveLength(2);
    expect(within(table).getAllByRole('row')).toHaveLength(3);
    expect(within(table).getByRole('cell', { name: 'Card A' })).toBeInTheDocument();
    expect(within(table).getByRole('cell', { name: 'Pendente' })).toBeInTheDocument();
  });

  it('renders GFM task lists with the checked state', () => {
    renderMarkdown('- [x] concluído\n- [ ] pendente');

    const items = within(screen.getByRole('list')).getAllByRole('listitem');
    expect(items).toHaveLength(2);

    const [done, pending] = screen.getAllByRole('checkbox');
    expect(done).toBeChecked();
    expect(pending).not.toBeChecked();
  });

  it('exposes the root with data-testid="markdown"', () => {
    renderMarkdown('conteúdo');

    expect(screen.getByTestId('markdown')).toBeInTheDocument();
  });

  it('forwards the className to the root', () => {
    renderMarkdown('conteúdo', 'minha-classe');

    expect(screen.getByTestId('markdown')).toHaveClass('minha-classe');
  });

  it('never renders raw HTML', () => {
    renderMarkdown('<span data-testid="cru">HTML cru</span>\n\n**negrito**');

    expect(screen.queryByTestId('cru')).not.toBeInTheDocument();
    expect(screen.getByTestId('markdown').querySelector('span')).toBeNull();
    // skipHtml drops the tags; the text content around them stays as plain text.
    expect(screen.getByTestId('markdown')).toHaveTextContent('HTML cru');
    expect(screen.getByText('negrito')).toBeInTheDocument();
    expect(document.querySelector('script')).toBeNull();
  });

  it('drops a raw script tag while keeping the surrounding markdown', () => {
    renderMarkdown('<script>alert("x")</script>\n\n# Título');

    expect(document.querySelector('script')).toBeNull();
    expect(screen.getByRole('heading', { name: 'Título' })).toBeInTheDocument();
  });
});

describe('Markdown variant="untrusted"', () => {
  function renderUntrusted(content: string) {
    return render(
      <ThemeProvider theme={theme}>
        <Markdown variant="untrusted">{content}</Markdown>
      </ThemeProvider>,
    );
  }

  it('opens every link in a new tab without opener, referrer or reputation', () => {
    renderUntrusted('[doc](https://exemplo.com/doc) e <https://exemplo.com/auto> e [mail](mailto:a@b.com)');

    const links = screen.getAllByRole('link');
    expect(links).toHaveLength(3);
    for (const link of links) {
      expect(link).toHaveAttribute('target', '_blank');
      expect(link).toHaveAttribute('rel', 'noopener noreferrer nofollow');
    }
    expect(screen.getByRole('link', { name: 'doc' })).toHaveAttribute('href', 'https://exemplo.com/doc');
  });

  it('never loads an image: it becomes a text link with the alt text', () => {
    renderUntrusted('![logo da empresa](https://rastreador.exemplo/pixel.png)');

    expect(document.querySelector('img')).toBeNull();
    const link = screen.getByRole('link', { name: 'logo da empresa' });
    expect(link).toHaveAttribute('href', 'https://rastreador.exemplo/pixel.png');
    expect(link).toHaveAttribute('rel', 'noopener noreferrer nofollow');
  });

  it('labels an image without alt text with its address', () => {
    renderUntrusted('![](https://rastreador.exemplo/pixel.png)');

    expect(document.querySelector('img')).toBeNull();
    expect(screen.getByRole('link', { name: 'https://rastreador.exemplo/pixel.png' })).toBeInTheDocument();
  });

  it('keeps raw HTML out: no script, no img tag, no iframe, text stays', () => {
    renderUntrusted('<script>alert(1)</script><img src="https://x.test/a.png" onerror="alert(1)"><iframe src="https://x.test"></iframe>\n\n# Título');

    expect(document.querySelector('script, img, iframe')).toBeNull();
    expect(screen.getByRole('heading', { name: 'Título' })).toBeInTheDocument();
  });

  it.each([
    ['javascript', '[clique](javascript:alert(1))'],
    ['data', '[clique](data:text/html;base64,PHNjcmlwdD4=)'],
    ['relative', '[clique](./outro.md)'],
  ])('leaves a %s link as plain text, never as a link', (_kind, content) => {
    renderUntrusted(content);

    expect(screen.queryByRole('link')).not.toBeInTheDocument();
    expect(screen.getByTestId('markdown')).toHaveTextContent('clique');
  });

  it('leaves the default variant untouched: images and links keep their usual rendering', () => {
    renderMarkdown('![logo](https://x.test/a.png) [doc](https://x.test/doc)');

    expect(screen.getByRole('img', { name: 'logo' })).toBeInTheDocument();
    expect(screen.getByRole('link', { name: 'doc' })).not.toHaveAttribute('target');
  });
});
