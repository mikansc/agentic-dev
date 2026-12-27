import { X } from 'lucide-react';
import { createContext, useCallback, useContext, useMemo, useState, type ReactNode } from 'react';
import styled from 'styled-components';
import { Button, SmartLink } from './button';
import { Text } from './typography';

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
  z-index: ${({ theme }) => theme.zIndex.toast};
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

const Action = styled(SmartLink)`
  color: ${({ theme }) => theme.colors.primary};
  font-size: ${({ theme }) => theme.fontSize.md};
  white-space: nowrap;
`;

/** The visible toast (D12): announced as a status, with a focusable action and a close button. */
export function Toast({ toast, onClose }: { toast: ToastContent; onClose: () => void }) {
  return (
    <Container role="status" data-testid="toast">
      <Text>{toast.message}</Text>
      {toast.action && <Action to={toast.action.to}>{toast.action.label}</Action>}
      <Button type="button" $variant="ghost" aria-label="Fechar toast" onClick={onClose}>
        <X size={14} />
      </Button>
    </Container>
  );
}

/**
 * Hosts the toast for every page of the authenticated app: it lives in the AppShell (#473).
 * A change of `scope` (the current project) clears it, as the per-project provider did on remount: a toast
 * and its action belong to the project that raised it.
 */
export function ToastProvider({ children, scope }: { children: ReactNode; scope?: string }) {
  const [toast, setToast] = useState<ToastContent | null>(null);
  const [toastScope, setToastScope] = useState(scope);
  if (toastScope !== scope) {
    setToastScope(scope);
    setToast(null);
  }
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
