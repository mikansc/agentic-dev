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
