import type { HTMLAttributes, TdHTMLAttributes, ThHTMLAttributes } from 'react';
import styled, { css } from 'styled-components';
import { Button } from './button';

/** Direções de ordenação aceitas por `aria-sort` e por `SortableTh`. */
export type SortDirection = 'ascending' | 'descending' | 'none';

/** Alinhamento horizontal de uma célula de `Td`. */
export type TdAlign = 'left' | 'right' | 'center';

/**
 * Contêiner com scroll horizontal seguro para tabelas largas.
 *
 * Envolve `Table` quando a soma das colunas pode exceder a largura
 * disponível, evitando que o layout da página ganhe scroll horizontal.
 */
export const TableContainer = styled.div`
  width: 100%;
`;

/** Tabela base do Design System: 100% de largura, 13px e bordas colapsadas. */
export const Table = styled.table`
  width: 100%;
  border-collapse: collapse;
  color: ${({ theme }) => theme.colors.text};
  font-size: ${({ theme }) => theme.fontSize.md};
  text-align: left;
`;

/** Estilos compartilhados pelo cabeçalho simples (`Th`) e pelo ordenável (`SortableTh`). */
const headerCellStyles = css`
  padding: ${({ theme }) => `${theme.space(2)} ${theme.space(2.5)}`};
  border-bottom: 1px solid ${({ theme }) => theme.colors.border};
  color: ${({ theme }) => theme.colors.textMuted};
  font-size: ${({ theme }) => theme.fontSize.sm};
  font-weight: 500;
  text-align: left;
  vertical-align: middle;
`;

/**
 * Célula de cabeçalho estática: 12px, tom secundário e peso 500.
 *
 * Use `SortableTh` quando a coluna puder ser ordenada.
 */
export const Th = styled.th`
  ${headerCellStyles}
  white-space: nowrap;
`;

export interface TdProps extends TdHTMLAttributes<HTMLTableCellElement> {
  /** Alinhamento horizontal da célula. Padrão: `left`. */
  $align?: TdAlign;
  /**
   * Usa `font-variant-numeric: tabular-nums` para alinhar dígitos em colunas
   * numéricas (custos, tokens, durações e contadores).
   */
  $numeric?: boolean;
}

/**
 * Célula de corpo alinhável e com numerais tabulares opcionais.
 *
 * `$numeric` só muda a variante numérica; combine com `$align="right"` para
 * obter a leitura esperada em colunas de valores.
 */
export const Td = styled.td<TdProps>`
  padding: ${({ theme }) => `${theme.space(2)} ${theme.space(2.5)}`};
  border-bottom: 1px solid ${({ theme }) => theme.colors.border};
  color: ${({ theme }) => theme.colors.text};
  text-align: ${({ $align = 'left' }) => $align};
  vertical-align: middle;
  ${({ $numeric }) =>
    $numeric &&
    css`
      font-variant-numeric: tabular-nums;
    `}
`;

const SortButton = styled.button`
  display: inline-flex;
  align-items: center;
  gap: ${({ theme }) => theme.space(1)};
  margin: 0;
  padding: 0;
  border: 0;
  background: transparent;
  color: inherit;
  font: inherit;
  font-weight: 500;
  cursor: pointer;
  &:focus-visible {
    outline: 2px solid ${({ theme }) => theme.colors.primary};
    outline-offset: 2px;
  }
`;

export interface SortableThProps extends Omit<ThHTMLAttributes<HTMLTableCellElement>, 'onClick'> {
  /**
   * Estado atual da ordenação, espelhado em `aria-sort` no `<th>`. Padrão:
   * `none`.
   */
  sort?: SortDirection;
  /** Aciona a ordenação da coluna por clique ou por `Enter`/`Espaço` no botão interno. */
  onSort?: () => void;
}

/**
 * Célula de cabeçalho ordenável com semântica ARIA e foco visível.
 *
 * O `<th>` carrega `aria-sort`; a interação vive em um `<button>` interno, o que
 * garante ativação por clique, `Enter` e `Espaço` sem handlers manuais de
 * teclado. O foco desenha 2px de `blueprint-cobalt` (`theme.colors.primary`).
 */
export function SortableTh({ sort = 'none', onSort, children, ...rest }: SortableThProps) {
  return (
    <Th aria-sort={sort} {...rest}>
      <SortButton type="button" onClick={onSort}>
        {children}
      </SortButton>
    </Th>
  );
}

export interface PaginationBarProps extends Omit<HTMLAttributes<HTMLElement>, 'children'> {
  /**
   * Página atual, indexada em zero (`0` é a primeira página). Quando
   * `onPageChange` é chamado, recebe a página de destino nessa mesma base.
   */
  page: number;
  /** Quantidade total de páginas; valores menores que 1 são exibidos como 1. */
  totalPages: number;
  /** Quantidade total de itens, exibida ao lado da página atual. */
  totalItems: number;
  /** Rótulo plural do que está sendo paginado, como `chamadas` ou `itens`. */
  itemLabel?: string;
  /** Recebe a página de destino quando o usuário aciona `Anterior` ou `Próxima`. */
  onPageChange: (page: number) => void;
}

const PaginationRoot = styled.nav`
  display: flex;
  align-items: center;
  gap: ${({ theme }) => theme.space(2)};
  flex-wrap: wrap;
`;

const PageSummary = styled.span`
  color: ${({ theme }) => theme.colors.textMuted};
  font-size: ${({ theme }) => theme.fontSize.sm};
  font-variant-numeric: tabular-nums;
`;

/**
 * Barra de paginação em pt-BR com limites desabilitados.
 *
 * Exibe `Página X de Y · N <itemLabel>` e usa os rótulos `Anterior` e
 * `Próxima`. `page` é indexado em zero, como os filtros de paginação já usados
 * no frontend; o resumo exibido mostra a página humana (`page + 1`).
 */
export function PaginationBar({
  page,
  totalPages,
  totalItems,
  itemLabel = 'itens',
  onPageChange,
  ...rest
}: PaginationBarProps) {
  const pages = Math.max(1, totalPages);

  return (
    <PaginationRoot aria-label="Paginação" {...rest}>
      <Button type="button" $size="sm" disabled={page <= 0} onClick={() => onPageChange(page - 1)}>
        Anterior
      </Button>
      <PageSummary>
        Página {page + 1} de {pages} · {totalItems} {itemLabel}
      </PageSummary>
      <Button type="button" $size="sm" disabled={page + 1 >= pages} onClick={() => onPageChange(page + 1)}>
        Próxima
      </Button>
    </PaginationRoot>
  );
}
