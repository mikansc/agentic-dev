import {
  useEffect,
  useRef,
  type HTMLAttributes,
  type KeyboardEvent,
  type KeyboardEventHandler,
  type ReactNode,
  type RefObject,
} from 'react';
import styled, { css } from 'styled-components';

/** Converte um valor numérico de comprimento em pixels; strings passam intactas. */
function cssLength(value: string | number): string {
  return typeof value === 'number' ? `${value}px` : value;
}

/** Alinhamento horizontal do `Popover` em relação ao elemento que o abre. */
export type PopoverAlign = 'left' | 'right';

/** Props puramente de estilo de `Popover`. */
export interface PopoverProps {
  /** Encosta o menu na borda esquerda (`left`) ou direita (`right`) do contêiner. Padrão: `left`. */
  $align?: PopoverAlign;
  /** Altura máxima antes de o conteúdo rolar internamente. Padrão: `280px`. */
  $maxHeight?: string;
  /**
   * Largura do popover; números são interpretados como pixels. Sempre limitada a
   * `calc(100vw - 32px)` para não ultrapassar a viewport. Omitida, ajusta ao conteúdo.
   */
  $width?: string | number;
}

/**
 * Superfície flutuante ancorada ao contêiner posicionado que envolve o trigger.
 *
 * Usa `position: absolute` a `calc(100% + 6px)` do contêiner, `zIndex.dropdown`
 * do tema, `theme.shadow` e `max-height` com `overflow-y: auto`. O chamador
 * deve deixar o elemento pai do trigger com `position: relative`.
 */
export const Popover = styled.div<PopoverProps>`
  position: absolute;
  top: calc(100% + 6px);
  ${({ $align = 'left' }) => ($align === 'right' ? 'right: 0;' : 'left: 0;')}
  z-index: ${({ theme }) => theme.zIndex.dropdown};
  max-height: ${({ $maxHeight = '280px' }) => $maxHeight};
  overflow-y: auto;
  padding: ${({ theme }) => theme.space(1)};
  display: flex;
  flex-direction: column;
  background: ${({ theme }) => theme.colors.surface};
  border: 1px solid ${({ theme }) => theme.colors.border};
  border-radius: ${({ theme }) => theme.radii.md};
  box-shadow: ${({ theme }) => theme.shadow};
  ${({ $width }) =>
    $width !== undefined &&
    css`
      width: ${cssLength($width)};
      max-width: calc(100vw - 32px);
    `}
`;

/** Props puramente de estilo de `DropdownItem`. */
export interface DropdownItemProps {
  /** Colore o texto com o token de perigo, para ações destrutivas. */
  $danger?: boolean;
}

/**
 * Item de menu com o visual do Design System.
 *
 * Já nasce com `role="menuitem"`, que é o que a navegação por setas do
 * `DropdownMenu` consulta. Aceita polimorfismo: `as="a"` e `as={Link}` mantêm
 * o mesmo estilo e removem o sublinhado global. O item habilitado combina o
 * fundo `surfaceRaised` com o contorno `Blueprint Cobalt` global de
 * `:focus-visible`; `$danger` usa o token de erro; `disabled` reduz a opacidade
 * e o remove da navegação por setas. `aria-disabled="true"` tem o mesmo visual,
 * mas continua focável pelas setas: serve ao item indisponível cuja explicação
 * (`aria-describedby`) precisa ser alcançada; quem usa deve ignorar o clique.
 */
export const DropdownItem = styled.button.attrs({ role: 'menuitem' })<DropdownItemProps>`
  display: flex;
  align-items: center;
  gap: ${({ theme }) => theme.space(2)};
  width: 100%;
  padding: ${({ theme }) => `${theme.space(2)} ${theme.space(2.5)}`};
  border: none;
  border-radius: ${({ theme }) => theme.radii.sm};
  background: transparent;
  color: ${({ $danger, theme }) => ($danger ? theme.colors.danger : theme.colors.text)};
  font: inherit;
  text-align: left;
  text-decoration: none;
  cursor: pointer;
  &:hover:not(:disabled):not([aria-disabled='true']), &:focus-visible {
    background: ${({ theme }) => theme.colors.surfaceRaised};
  }
  &:disabled, &[aria-disabled='true'] { opacity: 0.5; cursor: not-allowed; }
`;

/** Separador horizontal entre grupos de itens de um `DropdownMenu`. */
export const DropdownSeparator = styled.hr`
  width: 100%;
  margin: ${({ theme }) => theme.space(1)} 0;
  border: none;
  border-top: 1px solid ${({ theme }) => theme.colors.border};
`;

/** Opções de `usePopoverDismiss`. */
export interface PopoverDismissOptions {
  /** Controla a ativação dos listeners; quando `false`, nada é registrado. */
  open: boolean;
  /** Chamado ao clicar fora, pressionar `Escape` ou `Tab`. */
  onDismiss: () => void;
  /** Elemento do popover; cliques dentro dele não o fecham. */
  popoverRef: RefObject<HTMLElement | null>;
  /** Trigger que recebe o foco de volta ao fechar por `Escape`. */
  triggerRef?: RefObject<HTMLElement | null>;
}

/** Handlers devolvidos por `usePopoverDismiss`. */
export interface PopoverDismissHandlers {
  /** Deve ser aplicado ao elemento do popover para tratar `Escape` e `Tab`. */
  onKeyDown: KeyboardEventHandler<HTMLElement>;
}

/**
 * Comportamento de descarte compartilhado pelos overlays ancorados.
 *
 * Enquanto `open`, um `mousedown` fora do popover (e fora do trigger, para o
 * clique no trigger continuar alternando o menu) chama `onDismiss`. No
 * elemento do popover, `Escape` chama `preventDefault()` e
 * `stopPropagation()` antes de fechar e devolver o foco ao trigger — assim um
 * `Modal` ancestral não fecha junto. `Tab` fecha sem roubar o foco, deixando a
 * navegação seguir o fluxo normal.
 *
 * O hook não renderiza nada e pode ser usado por qualquer overlay ancorado que
 * siga o padrão de trigger + popover.
 */
export function usePopoverDismiss({
  open,
  onDismiss,
  popoverRef,
  triggerRef,
}: PopoverDismissOptions): PopoverDismissHandlers {
  useEffect(() => {
    if (!open) return undefined;
    const onMouseDown = (event: MouseEvent) => {
      const target = event.target;
      if (!(target instanceof Node)) return;
      if (popoverRef.current?.contains(target)) return;
      if (triggerRef?.current?.contains(target)) return;
      onDismiss();
    };
    document.addEventListener('mousedown', onMouseDown);
    return () => document.removeEventListener('mousedown', onMouseDown);
  }, [open, onDismiss, popoverRef, triggerRef]);

  function onKeyDown(event: KeyboardEvent<HTMLElement>) {
    if (!open) return;
    if (event.key === 'Escape') {
      event.preventDefault();
      event.stopPropagation();
      onDismiss();
      triggerRef?.current?.focus();
    } else if (event.key === 'Tab') {
      onDismiss();
    }
  }

  return { onKeyDown };
}

/** Props de `DropdownMenu`. */
export interface DropdownMenuProps extends Omit<HTMLAttributes<HTMLDivElement>, 'onKeyDown'> {
  /** Renderiza o menu apenas quando `true`; ao abrir, o primeiro item habilitado recebe o foco. */
  open: boolean;
  /** Fecha o menu por clique fora, `Escape` ou `Tab`. */
  onDismiss: () => void;
  /** Trigger que recebe o foco ao fechar por `Escape`. */
  triggerRef?: RefObject<HTMLElement | null>;
  /** Nome acessível do menu (`aria-label`). */
  label?: string;
  /** Alinhamento horizontal do popover. Padrão: `left`. */
  align?: PopoverAlign;
  /** Altura máxima antes do scroll interno. Padrão: `280px`. */
  maxHeight?: string;
  /**
   * Largura do menu; números são interpretados como pixels. Repassada ao
   * `Popover`, que a limita a `calc(100vw - 32px)`. Omitida, ajusta ao conteúdo.
   */
  width?: string | number;
  /** Handler adicional de teclado, executado depois da navegação de itens. */
  onKeyDown?: KeyboardEventHandler<HTMLDivElement>;
  children?: ReactNode;
}

/** Somente itens habilitados participam da navegação por setas. */
const MENU_ITEMS = '[role="menuitem"]:not([disabled])';

/**
 * Menu flutuante ancorado com navegação por teclado.
 *
 * Renderiza um `Popover` com `role="menu"` e move o foco para o primeiro
 * `[role="menuitem"]:not([disabled])` ao abrir. `ArrowDown`/`ArrowUp` circulam
 * apenas entre itens habilitados; `Home`/`End` vão ao primeiro e ao último.
 * `Escape` e `Tab` fecham pelo `usePopoverDismiss`, com `Escape` restaurando o
 * foco no trigger e sem propagar para ancestrais.
 *
 * O trigger e o menu devem compartilhar um contêiner `position: relative`.
 */
export function DropdownMenu({
  open,
  onDismiss,
  triggerRef,
  label,
  align,
  maxHeight,
  width,
  onKeyDown,
  children,
  ...rest
}: DropdownMenuProps) {
  const menuRef = useRef<HTMLDivElement>(null);
  const dismiss = usePopoverDismiss({ open, onDismiss, popoverRef: menuRef, triggerRef });

  useEffect(() => {
    if (!open) return;
    menuRef.current?.querySelector<HTMLElement>(MENU_ITEMS)?.focus();
  }, [open]);

  function handleKeyDown(event: KeyboardEvent<HTMLDivElement>) {
    dismiss.onKeyDown(event);
    if (event.defaultPrevented) {
      onKeyDown?.(event);
      return;
    }

    const items = Array.from(event.currentTarget.querySelectorAll<HTMLElement>(MENU_ITEMS));
    if (items.length > 0) {
      const current = items.indexOf(document.activeElement as HTMLElement);
      let next: HTMLElement | undefined;
      if (event.key === 'ArrowDown') {
        next = current === -1 ? items[0] : items[(current + 1) % items.length];
      } else if (event.key === 'ArrowUp') {
        next = current === -1 ? items[items.length - 1] : items[(current - 1 + items.length) % items.length];
      } else if (event.key === 'Home') {
        next = items[0];
      } else if (event.key === 'End') {
        next = items[items.length - 1];
      }
      if (next) {
        event.preventDefault();
        next.focus();
      }
    }

    onKeyDown?.(event);
  }

  if (!open) return null;

  return (
    <Popover
      ref={menuRef}
      role="menu"
      aria-label={label}
      $align={align}
      $maxHeight={maxHeight}
      $width={width}
      onKeyDown={handleKeyDown}
      {...rest}
    >
      {children}
    </Popover>
  );
}
