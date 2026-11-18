import { ChevronDown } from 'lucide-react';
import { useEffect, useRef, useState, type KeyboardEvent } from 'react';
import styled from 'styled-components';
import { Input } from '../../styles/ui';
import type { EpicSummary } from '../../types/api';
import { searchEpics } from './epicFilter';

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

const Popover = styled.div`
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

/** Search field and empty message stay outside `role="menu"` (D11); only the options are menuitems. */
const Search = styled(Input)`
  margin-bottom: 4px;
`;

const MenuList = styled.div`
  display: flex;
  flex-direction: column;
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

const Empty = styled.p`
  margin: 0;
  padding: 8px 10px;
  color: ${({ theme }) => theme.colors.textMuted};
  font-size: 13px;
`;

/**
 * Epic filter of the board (D1): its own component, following the ProjectSwitcher menu pattern. The menu
 * lists "Todos os épicos" plus the epics the caller already filtered as active (D2). A filtered epic that
 * left the list keeps its title through `title`, resolved by the page (D5). The search field filters the
 * already-loaded list in memory by title (D2), never refetching the epics.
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
  const [query, setQuery] = useState('');
  const wrapper = useRef<HTMLDivElement>(null);
  const trigger = useRef<HTMLButtonElement>(null);
  const search = useRef<HTMLInputElement>(null);
  const list = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (!open) return undefined;
    search.current?.focus();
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

  const toggle = () => {
    if (open) {
      setOpen(false);
      return;
    }
    // A fresh search per opening (D14), so the previous term never hides the list unexpectedly.
    setQuery('');
    setOpen(true);
  };

  // Only the rendered menuitems are navigable (D17): the search filters the list, so hidden epics are
  // absent from the DOM and the arrow keys wrap over the visible options.
  const onKeyDown = (e: KeyboardEvent) => {
    const visible = Array.from(list.current?.querySelectorAll<HTMLButtonElement>('[role="menuitem"]') ?? []);
    const index = visible.indexOf(document.activeElement as HTMLButtonElement);
    if (e.key === 'ArrowDown') {
      e.preventDefault();
      if (index === -1) visible[0]?.focus();
      else visible[(index + 1) % visible.length]?.focus();
    } else if (e.key === 'ArrowUp') {
      e.preventDefault();
      // Going up from the first item returns to the search field, closing the field/item loop (D13).
      if (index === -1) visible[visible.length - 1]?.focus();
      else if (index === 0) search.current?.focus();
      else visible[index - 1]?.focus();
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

  const matched = searchEpics(epics, query);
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
        onClick={toggle}
      >
        <Name>{label}</Name>
        <ChevronDown size={14} />
      </Trigger>
      {open && (
        <Popover onKeyDown={onKeyDown}>
          <Search
            ref={search}
            type="search"
            aria-label="Buscar épico"
            placeholder="Buscar épico"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
          />
          <MenuList ref={list} role="menu" aria-label="Épicos">
            <Item
              role="menuitem"
              aria-current={epicId ? undefined : 'true'}
              onClick={() => select(undefined)}
            >
              <Name style={{ fontWeight: 400 }}>Todos os épicos</Name>
            </Item>
            {matched.map((epic) => (
              <Item
                key={epic.id}
                role="menuitem"
                aria-current={epic.id === epicId ? 'true' : undefined}
                title={epic.title}
                onClick={() => select(epic.id)}
              >
                <Name style={{ fontWeight: 400 }}>{epic.title}</Name>
              </Item>
            ))}
          </MenuList>
          {query.trim() !== '' && matched.length === 0 && (
            <Empty role="status">Nenhum épico encontrado</Empty>
          )}
        </Popover>
      )}
    </Wrapper>
  );
}
