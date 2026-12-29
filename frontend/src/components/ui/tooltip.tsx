import { useCallback, useId, useLayoutEffect, useRef, useState, type ReactNode } from 'react';
import { createPortal } from 'react-dom';
import styled from 'styled-components';

/** Distância vertical entre o gatilho e o balão, em pixels. */
const TOOLTIP_GAP = 6;

/** Margem mínima entre o balão e a borda da janela, em pixels. */
const VIEWPORT_MARGIN = 8;

const Trigger = styled.span`
  display: inline-flex;
  align-items: center;
  border-radius: ${({ theme }) => theme.radii.sm};
  cursor: default;

  &:focus-visible {
    outline: 2px solid ${({ theme }) => theme.colors.primary};
    outline-offset: 2px;
  }
`;

const Bubble = styled.span`
  position: fixed;
  z-index: ${({ theme }) => theme.zIndex.tooltip};
  max-width: 280px;
  padding: ${({ theme }) => `${theme.space(1.5)} ${theme.space(2)}`};
  border: 1px solid ${({ theme }) => theme.colors.border};
  border-radius: ${({ theme }) => theme.radii.sm};
  background: ${({ theme }) => theme.colors.surfaceRaised};
  color: ${({ theme }) => theme.colors.text};
  box-shadow: ${({ theme }) => theme.shadow};
  font-size: ${({ theme }) => theme.fontSize.sm};
  line-height: 1.4;
  pointer-events: none;
  overflow-wrap: anywhere;
`;

interface Position {
  top: number;
  left: number;
}

export interface TooltipProps {
  /** Texto do balão; vazio ou ausente desliga o tooltip e devolve apenas os filhos. */
  content?: string | null;
  /** Elemento ancorado (tipicamente um ícone); o gatilho recebe foco por teclado. */
  children: ReactNode;
  /** Quando `false`, o gatilho fica fora da ordem de Tab (ex.: controle desabilitado); o balão abre só por hover. */
  focusable?: boolean;
}

/**
 * Tooltip do Design System: balão por portal, aberto por hover e foco por
 * teclado, fechado com Esc. Posicionado em `position: fixed` abaixo do gatilho
 * e contido na janela, portanto nunca é cortado por contêineres com rolagem.
 * Substitui o atributo `title` nativo em controles que mostram só o ícone.
 */
export function Tooltip({ content, children, focusable = true }: TooltipProps) {
  const id = useId();
  const triggerRef = useRef<HTMLSpanElement>(null);
  const bubbleRef = useRef<HTMLSpanElement>(null);
  const [open, setOpen] = useState(false);
  const [position, setPosition] = useState<Position | null>(null);

  const show = useCallback(() => setOpen(true), []);
  const hide = useCallback(() => {
    setOpen(false);
    setPosition(null);
  }, []);

  useLayoutEffect(() => {
    if (!open || !triggerRef.current || !bubbleRef.current) return;
    const anchor = triggerRef.current.getBoundingClientRect();
    const { width, height } = bubbleRef.current.getBoundingClientRect();
    const maxLeft = window.innerWidth - width - VIEWPORT_MARGIN;
    const left = Math.max(VIEWPORT_MARGIN, Math.min(anchor.left + anchor.width / 2 - width / 2, maxLeft));
    const below = anchor.bottom + TOOLTIP_GAP;
    const top = below + height > window.innerHeight - VIEWPORT_MARGIN ? anchor.top - TOOLTIP_GAP - height : below;
    setPosition({ top, left });
  }, [open, content]);

  if (!content) return <>{children}</>;

  return (
    <>
      <Trigger
        ref={triggerRef}
        tabIndex={focusable ? 0 : undefined}
        aria-describedby={open ? id : undefined}
        onMouseEnter={show}
        onMouseLeave={hide}
        onFocus={show}
        onBlur={hide}
        onKeyDown={(event) => event.key === 'Escape' && hide()}
      >
        {children}
      </Trigger>
      {open &&
        createPortal(
          <Bubble
            ref={bubbleRef}
            id={id}
            role="tooltip"
            style={{ top: position?.top ?? 0, left: position?.left ?? 0, visibility: position ? 'visible' : 'hidden' }}
          >
            {content}
          </Bubble>,
          document.body,
        )}
    </>
  );
}
