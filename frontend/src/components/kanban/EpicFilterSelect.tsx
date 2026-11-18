import { ChevronDown } from 'lucide-react';
import { useEffect, useRef, useState, type KeyboardEvent } from 'react';
import styled from 'styled-components';
import type { EpicSummary } from '../../types/api';

/** Fixed width (D6) so switching epics never shifts the header; the title is cut by CSS, never truncated. */
const EPIC_FILTER_WIDTH = 240;

const Wrapper = styled.div`
  position: relative;
  min-width: 0;
  max-width: calc(100vw - 32px);
`;

const Trigger = styled.button`
  display: inline-flex;
  align-items: center;
  gap: 8px;
  width: ${EPIC_FILTER_WIDTH}px;
  max-width: 100%;
  padding: 6px 10px;
  border-radius: ${({ theme }) => theme.radii.sm};
  border: 1px solid ${({ theme }) => theme.colors.border};
  background: ${({ theme }) => theme.colors.surfaceRaised};
  color: ${({ theme }) => theme.colors.text};
  cursor: pointer;
  &:hover { border-color: ${({ theme }) => theme.colors.primary}; }
  svg { flex-shrink: 0; }
`;

const Name = styled.span`
  flex: 1;
  min-width: 0;
  text-align: left;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  font-weight: 600;
`;

const Menu = styled.div`
  position: absolute;
  top: calc(100% + 6px);
  left: 0;
  z-index: 40;
  width: 280px;
  max-width: calc(100vw - 32px);
  padding: 4px;
  display: flex;
  flex-direction: column;
  background: ${({ theme }) => theme.colors.surface};
  border: 1px solid ${({ theme }) => theme.colors.border};
  border-radius: ${({ theme }) => theme.radii.md};
  box-shadow: ${({ theme }) => theme.shadow};
`;

const Item = styled.button`
  display: flex;
  align-items: center;
  gap: 8px;
  width: 100%;
  padding: 8px 10px;
  border: none;
  border-radius: ${({ theme }) => theme.radii.sm};
  background: transparent;
  color: ${({ theme }) => theme.colors.text};
  text-align: left;
  cursor: pointer;
  &[aria-current='true'] { background: ${({ theme }) => theme.colors.primaryMuted}; }
  &:hover, &:focus-visible { background: ${({ theme }) => theme.colors.surfaceRaised}; outline: none; }
`;

/**
 * Epic filter of the board (D1): its own component, following the ProjectSwitcher menu pattern. The menu
 * lists "Todos os épicos" plus the epics the caller already filtered as active (D2). A filtered epic that
 * left the list keeps its title through `title`, resolved by the page (D5).
 */
export function EpicFilterSelect({
  epics,
  epicId,
  title,
  onSelect,
}: {
  epics: EpicSummary[];
  epicId?: string;
  title: string;
  onSelect: (epicId: string | undefined) => void;
}) {
  const [open, setOpen] = useState(false);
  const wrapper = useRef<HTMLDivElement>(null);
  const trigger = useRef<HTMLButtonElement>(null);
  const items = useRef<(HTMLButtonElement | null)[]>([]);

  useEffect(() => {
    if (!open) return undefined;
    items.current[0]?.focus();
    const onMouseDown = (e: MouseEvent) => {
      if (!wrapper.current?.contains(e.target as Node)) setOpen(false);
    };
    document.addEventListener('mousedown', onMouseDown);
    return () => document.removeEventListener('mousedown', onMouseDown);
  }, [open]);

  const close = (refocus: boolean) => {
    setOpen(false);
    if (refocus) trigger.current?.focus();
  };

  const onMenuKeyDown = (e: KeyboardEvent) => {
    const all = items.current.filter((el): el is HTMLButtonElement => el !== null);
    const index = all.indexOf(document.activeElement as HTMLButtonElement);
    if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
      e.preventDefault();
      const step = e.key === 'ArrowDown' ? 1 : -1;
      all[(index + step + all.length) % all.length]?.focus();
    } else if (e.key === 'Escape') {
      e.preventDefault();
      close(true);
    } else if (e.key === 'Tab') {
      close(false);
    }
  };

  const select = (id: string | undefined) => {
    close(false);
    onSelect(id);
  };

  const label = epicId ? title : 'Todos';
  return (
    <Wrapper ref={wrapper}>
      <Trigger
        ref={trigger}
        type="button"
        aria-haspopup="menu"
        aria-expanded={open}
        aria-label={`Épico: ${label}`}
        title={label}
        onClick={() => setOpen((o) => !o)}
      >
        <Name>{label}</Name>
        <ChevronDown size={14} />
      </Trigger>
      {open && (
        <Menu role="menu" aria-label="Épicos" onKeyDown={onMenuKeyDown}>
          <Item
            ref={(el) => {
              items.current[0] = el;
            }}
            role="menuitem"
            aria-current={epicId ? undefined : 'true'}
            onClick={() => select(undefined)}
          >
            <Name style={{ fontWeight: 400 }}>Todos os épicos</Name>
          </Item>
          {epics.map((epic, i) => (
            <Item
              key={epic.id}
              ref={(el) => {
                items.current[i + 1] = el;
              }}
              role="menuitem"
              aria-current={epic.id === epicId ? 'true' : undefined}
              title={epic.title}
              onClick={() => select(epic.id)}
            >
              <Name style={{ fontWeight: 400 }}>{epic.title}</Name>
            </Item>
          ))}
        </Menu>
      )}
    </Wrapper>
  );
}
