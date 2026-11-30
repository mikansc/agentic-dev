import { X } from 'lucide-react';
import { createContext, useCallback, useContext, useMemo, useState, type ReactNode } from 'react';
import { Link, useInRouterContext } from 'react-router';
import styled, { css } from 'styled-components';
import { Button } from '../../styles/ui';

/** Action of a toast: a focusable link to the place it announces. */
export interface ToastAction {
  label: string;
  to: string;
}

export interface ToastContent {
  message: string;
  action?: ToastAction;
}

interface ToastContextValue {
  showToast: (toast: ToastContent) => void;
}

const ToastContext = createContext<ToastContextValue | null>(null);

/** Shows a persistent toast (D7): it stays until the user closes it or another toast replaces it. */
export function useToast(): ToastContextValue {
  const value = useContext(ToastContext);
  if (!value) throw new Error('useToast must be used inside ToastProvider');
  return value;
}

const Container = styled.div`
  position: fixed;
  right: ${({ theme }) => theme.space(4)};
  bottom: ${({ theme }) => theme.space(4)};
  z-index: 60;
  display: flex;
  align-items: center;
  gap: ${({ theme }) => theme.space(3)};
  max-width: min(480px, calc(100vw - ${({ theme }) => theme.space(8)}));
  padding: ${({ theme }) => `${theme.space(2)} ${theme.space(3)}`};
  background: ${({ theme }) => theme.colors.surfaceRaised};
  border: 1px solid ${({ theme }) => theme.colors.border};
  border-radius: ${({ theme }) => theme.radii.md};
  box-shadow: ${({ theme }) => theme.shadow};
`;

const Message = styled.span`
  font-size: 13px;
`;

const actionCss = css`
  color: ${({ theme }) => theme.colors.primary};
  font-size: 13px;
  white-space: nowrap;
`;

const ActionLink = styled(Link)`${actionCss}`;
const ActionAnchor = styled.a`${actionCss}`;

/** Same fallback as CardRefs: a link when a router is available, a plain anchor otherwise. */
function ToastLink({ action }: { action: ToastAction }) {
  const inRouter = useInRouterContext();
  return inRouter ? (
    <ActionLink to={action.to}>{action.label}</ActionLink>
  ) : (
    <ActionAnchor href={action.to}>{action.label}</ActionAnchor>
  );
}

/** The visible toast (D12): announced as a status, with a focusable action and a close button. */
export function Toast({ toast, onClose }: { toast: ToastContent; onClose: () => void }) {
  return (
    <Container role="status" data-testid="toast">
      <Message>{toast.message}</Message>
      {toast.action && <ToastLink action={toast.action} />}
      <Button type="button" $variant="ghost" aria-label="Fechar toast" onClick={onClose}>
        <X size={14} />
      </Button>
    </Container>
  );
}

/** Hosts the toast for every page of the project (D6). */
export function ToastProvider({ children }: { children: ReactNode }) {
  const [toast, setToast] = useState<ToastContent | null>(null);
  const showToast = useCallback((next: ToastContent) => setToast(next), []);
  const dismiss = useCallback(() => setToast(null), []);
  const value = useMemo(() => ({ showToast }), [showToast]);

  return (
    <ToastContext.Provider value={value}>
      {children}
      {toast && <Toast toast={toast} onClose={dismiss} />}
    </ToastContext.Provider>
  );
}
