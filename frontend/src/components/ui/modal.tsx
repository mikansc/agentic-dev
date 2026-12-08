import { X } from 'lucide-react';
import { useEffect, useRef, useState, type ReactNode } from 'react';
import styled from 'styled-components';
import { Button } from './button';

/** Larguras de `Modal` em pixels, por chave de `$size`. */
const MODAL_WIDTHS = { sm: '440px', md: '600px', lg: '960px' } as const;

/** Tamanho de `Modal`: `sm` (440px), `md` (600px) ou `lg` (960px). */
export type ModalSize = keyof typeof MODAL_WIDTHS;

const Backdrop = styled.div`
  position: fixed;
  inset: 0;
  background: ${({ theme }) => theme.colors.backdrop};
  display: grid;
  place-items: center;
  z-index: ${({ theme }) => theme.zIndex.modal};
  padding: ${({ theme }) => theme.space(4)};
`;

const Dialog = styled.div<{ $size: ModalSize }>`
  width: min(${({ $size }) => MODAL_WIDTHS[$size]}, 100%);
  max-height: 90vh;
  display: flex;
  flex-direction: column;
  background: ${({ theme }) => theme.colors.surface};
  border: 1px solid ${({ theme }) => theme.colors.border};
  border-radius: ${({ theme }) => theme.radii.lg};
  box-shadow: ${({ theme }) => theme.shadow};
  &:focus-visible { outline: none; }
`;

const Header = styled.header`
  display: flex;
  align-items: center;
  gap: 8px;
  padding: ${({ theme }) => theme.space(4)};
  border-bottom: 1px solid ${({ theme }) => theme.colors.border};
  h2 { margin: 0; font-size: 16px; flex: 1; }
`;

const Body = styled.div`
  padding: ${({ theme }) => theme.space(4)};
  overflow-y: auto;
  display: flex;
  flex-direction: column;
  gap: ${({ theme }) => theme.space(3)};
`;

const FOCUSABLE =
  'a[href], button:not([disabled]), input:not([disabled]):not([type="hidden"]), select:not([disabled]), textarea:not([disabled]), [tabindex]';

interface OpenModal {
  dialog: HTMLElement | null;
  opener: HTMLElement | null;
  /** The modal the opener lives in: a swap removes the opener with it, so focus goes back to where that one came from. */
  openedFrom: OpenModal | undefined;
}

/** Open modals, oldest first: only the last one reacts to the keyboard, since nested ones share the same window. */
const openModals: OpenModal[] = [];

function trackOpener(): OpenModal {
  const active = document.activeElement;
  // Focus on the body has no opener to go back to: a submit button disabled while saving drops it there, for one.
  const opener = active instanceof HTMLElement && active !== document.body ? active : null;
  return { dialog: null, opener, openedFrom: openModals.filter((m) => !opener || m.dialog?.contains(opener)).at(-1) };
}

function restoreFocus(closed: OpenModal) {
  // Focus anywhere else means something took it on purpose, such as the modal that replaced this one.
  if (document.activeElement && document.activeElement !== document.body) return;
  let origin: OpenModal | undefined = closed;
  while (origin && !origin.opener?.isConnected) origin = origin.openedFrom;
  const target = origin?.opener ?? null;
  const top = openModals.at(-1)?.dialog;
  (top && !top.contains(target) ? top : target)?.focus();
}

function cycleTab(e: KeyboardEvent, dialog: HTMLElement) {
  const focusable = [...dialog.querySelectorAll<HTMLElement>(FOCUSABLE)].filter((el) => el.tabIndex >= 0);
  const first = focusable[0];
  const last = focusable.at(-1);
  const active = document.activeElement;
  const outside = !dialog.contains(active);
  if (e.shiftKey && (outside || active === dialog || active === first)) {
    e.preventDefault();
    last?.focus();
  } else if (!e.shiftKey && (outside || active === last)) {
    e.preventDefault();
    first?.focus();
  }
}

export interface ModalProps {
  /** Título exibido no cabeçalho e usado como nome acessível do diálogo. */
  title: string;
  /** Chamado ao clicar no backdrop, no botão de fechar ou pressionar `Escape`. */
  onClose: () => void;
  /** Conteúdo do corpo do modal. */
  children: ReactNode;
  /**
   * Largura máxima do diálogo: `sm` (440px), `md` (600px) ou `lg` (960px).
   * Padrão: `lg`, preservando os modais existentes.
   */
  $size?: ModalSize;
}

/**
 * Diálogo modal com focus trap, restauração de foco e pilha de modais aninhados.
 *
 * Só o modal do topo da pilha responde a `Escape` e `Tab`, então vários modais
 * podem conviver na mesma janela sem disputar o teclado. O foco volta para o
 * elemento que abriu o modal quando ele fecha, exceto se outro elemento já
 * tomou o foco de propósito. Sob `StrictMode`, o efeito é remontado sem fechar
 * o modal, e o foco não é roubado de volta. A largura vem de `$size` e o
 * backdrop e o empilhamento usam os tokens `theme.colors.backdrop` e
 * `theme.zIndex.modal`.
 */
export function Modal({ title, onClose, children, $size = 'lg' }: ModalProps) {
  const dialogRef = useRef<HTMLDivElement>(null);
  // Read while rendering: a child's autoFocus runs before any effect, which would already see the focus inside.
  const [modal] = useState(trackOpener);

  useEffect(() => {
    const dialog = dialogRef.current!;
    modal.dialog = dialog;
    openModals.push(modal);
    if (!dialog.contains(document.activeElement)) dialog.focus();
    return () => {
      openModals.splice(openModals.indexOf(modal), 1);
      // Still in the DOM means StrictMode is replaying the effect, not a close.
      if (!dialog.isConnected) restoreFocus(modal);
    };
  }, [modal]);

  // Apart from the effect above: callers pass onClose inline, and rerunning that one would reorder the stack on each render.
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      // Closing can flush between two listeners of one event, making the modal below the top: defaultPrevented stops it.
      if (e.defaultPrevented || openModals.at(-1) !== modal) return;
      if (e.key === 'Escape') {
        e.preventDefault();
        onClose();
      } else if (e.key === 'Tab') {
        cycleTab(e, modal.dialog!);
      }
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [modal, onClose]);

  return (
    <Backdrop onClick={onClose}>
      <Dialog
        ref={dialogRef}
        role="dialog"
        aria-modal="true"
        aria-label={title}
        tabIndex={-1}
        $size={$size}
        onClick={(e) => e.stopPropagation()}
      >
        <Header>
          <h2>{title}</h2>
          <Button $variant="ghost" onClick={onClose} aria-label="Fechar">
            <X size={16} />
          </Button>
        </Header>
        <Body>{children}</Body>
      </Dialog>
    </Backdrop>
  );
}
