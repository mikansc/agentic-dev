import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import type { ReactElement } from 'react';
import { renderToString } from 'react-dom/server';
import { ServerStyleSheet, ThemeProvider } from 'styled-components';
import { theme } from '../../styles/theme';
import {
  PaginationBar,
  SortableTh,
  Table,
  TableContainer,
  Td,
  Th,
  type SortDirection,
} from './table';

function cssOf(ui: ReactElement) {
  const sheet = new ServerStyleSheet();
  try {
    renderToString(sheet.collectStyles(<ThemeProvider theme={theme}>{ui}</ThemeProvider>));
    return sheet.getStyleTags();
  } finally {
    sheet.seal();
  }
}

const themed = (ui: ReactElement) => <ThemeProvider theme={theme}>{ui}</ThemeProvider>;

function SampleTable({ sort }: { sort?: SortDirection }) {
  return (
    <Table>
      <thead>
        <tr>
          <Th>Agente</Th>
          <SortableTh sort={sort} onSort={() => {}}>
            Custo
          </SortableTh>
        </tr>
      </thead>
      <tbody>
        <tr>
          <Td>Implementer</Td>
          <Td $numeric $align="right">
            12,84
          </Td>
        </tr>
      </tbody>
    </Table>
  );
}

describe('table primitives', () => {
  it('renders a semantic table inside a horizontally scrollable container', () => {
    render(
      themed(
        <TableContainer data-testid="scroll">
          <SampleTable />
        </TableContainer>,
      ),
    );

    expect(screen.getByRole('table')).toBeInTheDocument();
    expect(screen.getAllByRole('columnheader')).toHaveLength(2);
    expect(screen.getAllByRole('cell')).toHaveLength(2);
    expect(screen.getByRole('cell', { name: '12,84' })).toBeInTheDocument();

    const css = cssOf(
      <TableContainer data-testid="scroll">
        <SampleTable />
      </TableContainer>,
    );
    expect(css).toContain('overflow-x:auto');
    expect(css).toContain('width:100%');
  });

  it('uses the 13px table scale with collapsed borders', () => {
    const css = cssOf(<SampleTable />);

    expect(css).toContain('border-collapse:collapse');
    expect(css).toContain('font-size:13px');
  });

  it('renders the 12px muted 500-weight header cells', () => {
    const css = cssOf(<Th>Agente</Th>);

    expect(css).toContain('padding:8px 10px');
    expect(css).toContain('border-bottom:1px solid #272f3a');
    expect(css).toContain('color:#8b95a5');
    expect(css).toContain('font-size:12px');
    expect(css).toContain('font-weight:500');
  });

  it('aligns Td on demand and defaults to the left', () => {
    expect(cssOf(<Td>x</Td>)).toContain('text-align:left');
    expect(cssOf(<Td $align="right">x</Td>)).toContain('text-align:right');
    expect(cssOf(<Td $align="center">x</Td>)).toContain('text-align:center');
  });

  it('only emits tabular-nums for numeric Td cells', () => {
    const numeric = cssOf(<Td $numeric>1.234</Td>);
    expect(numeric).toContain('font-variant-numeric:tabular-nums');

    const textual = cssOf(<Td>Implementer</Td>);
    expect(textual).not.toContain('font-variant-numeric');
  });

  it('does not leak the style props to the DOM', () => {
    render(
      themed(
        <SampleTable />,
      ),
    );

    const cell = screen.getByRole('cell', { name: '12,84' });
    expect(cell).not.toHaveAttribute('$numeric');
    expect(cell).not.toHaveAttribute('$align');
  });
});

describe('SortableTh', () => {
  it('exposes the sort state through aria-sort and defaults to none', () => {
    const { rerender } = render(
      themed(
        <table>
          <thead>
            <tr>
              <SortableTh>Custo</SortableTh>
            </tr>
          </thead>
        </table>,
      ),
    );

    const header = screen.getByRole('columnheader', { name: 'Custo' });
    expect(header).toHaveAttribute('aria-sort', 'none');

    rerender(
      themed(
        <table>
          <thead>
            <tr>
              <SortableTh sort="ascending">Custo</SortableTh>
            </tr>
          </thead>
        </table>,
      ),
    );
    expect(screen.getByRole('columnheader', { name: 'Custo' })).toHaveAttribute('aria-sort', 'ascending');
  });

  it('activates onSort by click and by keyboard on the inner button', async () => {
    const user = userEvent.setup();
    const onSort = vi.fn();
    render(
      themed(
        <table>
          <thead>
            <tr>
              <SortableTh onSort={onSort}>Tokens</SortableTh>
            </tr>
          </thead>
        </table>,
      ),
    );

    const button = screen.getByRole('button', { name: 'Tokens' });
    await user.click(button);
    expect(onSort).toHaveBeenCalledTimes(1);

    button.focus();
    await user.keyboard('{Enter}');
    await user.keyboard(' ');
    expect(onSort).toHaveBeenCalledTimes(3);
  });

  it('draws a 2px blueprint-cobalt focus ring', () => {
    const css = cssOf(
      <table>
        <thead>
          <tr>
            <SortableTh>Custo</SortableTh>
          </tr>
        </thead>
      </table>,
    );

    expect(css).toContain('outline:2px solid #6c8cff');
    expect(css).toContain('outline-offset:2px');
  });
});

describe('PaginationBar', () => {
  it('shows the page, total pages and pt-BR item label', () => {
    render(themed(<PaginationBar page={1} totalPages={3} totalItems={42} itemLabel="chamadas" onPageChange={() => {}} />));

    expect(screen.getByRole('navigation', { name: 'Paginação' })).toBeInTheDocument();
    expect(screen.getByText('Página 2 de 3 · 42 chamadas')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Anterior' })).toBeEnabled();
    expect(screen.getByRole('button', { name: 'Próxima' })).toBeEnabled();
  });

  it('navigates to the previous and next pages', async () => {
    const user = userEvent.setup();
    const onPageChange = vi.fn();
    render(themed(<PaginationBar page={1} totalPages={3} totalItems={42} onPageChange={onPageChange} />));

    await user.click(screen.getByRole('button', { name: 'Anterior' }));
    expect(onPageChange).toHaveBeenLastCalledWith(0);

    await user.click(screen.getByRole('button', { name: 'Próxima' }));
    expect(onPageChange).toHaveBeenLastCalledWith(2);
  });

  it('disables the limits on the first and last pages', () => {
    const { rerender } = render(
      <ThemeProvider theme={theme}>
        <PaginationBar page={0} totalPages={3} totalItems={42} onPageChange={() => {}} />
      </ThemeProvider>,
    );
    expect(screen.getByRole('button', { name: 'Anterior' })).toBeDisabled();
    expect(screen.getByRole('button', { name: 'Próxima' })).toBeEnabled();

    rerender(
      <ThemeProvider theme={theme}>
        <PaginationBar page={2} totalPages={3} totalItems={42} onPageChange={() => {}} />
      </ThemeProvider>,
    );
    expect(screen.getByRole('button', { name: 'Anterior' })).toBeEnabled();
    expect(screen.getByRole('button', { name: 'Próxima' })).toBeDisabled();
  });

  it('normalizes an empty pagination to one page', () => {
    render(themed(<PaginationBar page={0} totalPages={0} totalItems={0} onPageChange={() => {}} />));

    expect(screen.getByText('Página 1 de 1 · 0 itens')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Anterior' })).toBeDisabled();
    expect(screen.getByRole('button', { name: 'Próxima' })).toBeDisabled();
  });

  it('keeps the pagination controls out of the DOM props', () => {
    render(
      themed(
        <PaginationBar
          page={1}
          totalPages={3}
          totalItems={42}
          itemLabel="chamadas"
          onPageChange={() => {}}
          data-testid="pagination"
        />,
      ),
    );

    const bar = screen.getByTestId('pagination');
    expect(bar).not.toHaveAttribute('page');
    expect(bar).not.toHaveAttribute('totalPages');
    expect(bar).not.toHaveAttribute('totalItems');
    expect(bar).not.toHaveAttribute('itemLabel');
    expect(bar).not.toHaveAttribute('onPageChange');
  });
});
