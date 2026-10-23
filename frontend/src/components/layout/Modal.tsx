import { X } from 'lucide-react';
import { useEffect, type ReactNode } from 'react';
import styled from 'styled-components';
import { Button } from '../../styles/ui';

const Backdrop = styled.div`
  position: fixed;
  inset: 0;
  background: rgba(0, 0, 0, 0.55);
  display: grid;
  place-items: center;
  z-index: 50;
  padding: ${({ theme }) => theme.space(4)};
`;

const Dialog = styled.div`
  width: min(960px, 100%);
  max-height: 90vh;
  display: flex;
  flex-direction: column;
  background: ${({ theme }) => theme.colors.surface};
  border: 1px solid ${({ theme }) => theme.colors.border};
  border-radius: ${({ theme }) => theme.radii.lg};
  box-shadow: ${({ theme }) => theme.shadow};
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

export function Modal({ title, onClose, children }: { title: string; onClose: () => void; children: ReactNode }) {
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => e.key === 'Escape' && onClose();
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [onClose]);

  return (
    <Backdrop onClick={onClose}>
      <Dialog role="dialog" aria-label={title} onClick={(e) => e.stopPropagation()}>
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
