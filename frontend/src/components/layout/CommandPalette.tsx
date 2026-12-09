import { useQuery } from '@tanstack/react-query';
import { useEffect, useMemo, useRef, useState, type KeyboardEvent } from 'react';
import { useNavigate } from 'react-router';
import styled from 'styled-components';
import { queryKeys } from '../../hooks/useWebSocket';
import { projectPath, RUNNER_PATH, SETTINGS_PATH } from '../../routes/paths';
import { api } from '../../services/api';
import { useShell } from './ShellContext';

interface PaletteItem {
  id: string;
  kind: 'project' | 'navigation' | 'action';
  label: string;
  hint: string | null;
  to?: string;
  run?: () => void;
}

const Overlay = styled.div`
  position: fixed;
  inset: 0;
  display: flex;
  align-items: flex-start;
  justify-content: center;
  padding-top: 12vh;
  background: ${({ theme }) => theme.colors.backdrop};
  z-index: ${({ theme }) => theme.zIndex.modal};
`;

const Panel = styled.div`
  width: min(560px, 92vw);
  overflow: hidden;
  border: 1px solid ${({ theme }) => theme.colors.border};
  border-radius: ${({ theme }) => theme.radii.md};
  background: ${({ theme }) => theme.colors.surface};
  box-shadow: ${({ theme }) => theme.shadow};
`;

const Search = styled.input`
  width: 100%;
  padding: ${({ theme }) => theme.space(3)};
  border: 0;
  border-bottom: 1px solid ${({ theme }) => theme.colors.border};
  background: transparent;
  color: ${({ theme }) => theme.colors.text};
  font-size: ${({ theme }) => theme.fontSize.base};
  outline: none;
`;

const List = styled.ul`
  list-style: none;
  margin: 0;
  padding: 4px;
  max-height: 320px;
  overflow-y: auto;
`;

const Item = styled.li<{ $active: boolean }>`
  display: flex;
  align-items: baseline;
  justify-content: space-between;
  gap: ${({ theme }) => theme.space(3)};
  padding: 8px ${({ theme }) => theme.space(3)};
  border-radius: ${({ theme }) => theme.radii.sm};
  cursor: pointer;
  background: ${({ theme, $active }) => ($active ? theme.colors.primaryMuted : 'transparent')};
  color: ${({ theme }) => theme.colors.text};
`;

const Hint = styled.span`
  font-size: ${({ theme }) => theme.fontSize.sm};
  color: ${({ theme }) => theme.colors.textMuted};
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
`;

const Kind = styled.span`
  font-size: ${({ theme }) => theme.fontSize.xs};
  color: ${({ theme }) => theme.colors.textMuted};
`;

const Empty = styled.li`
  padding: ${({ theme }) => theme.space(3)};
  color: ${({ theme }) => theme.colors.textMuted};
  font-size: ${({ theme }) => theme.fontSize.md};
`;

interface Props {
  open: boolean;
  onClose: () => void;
}

const NAV_ITEMS: PaletteItem[] = [
  { id: 'nav-home', kind: 'navigation', label: 'Início', hint: null, to: '/' },
  { id: 'nav-runner', kind: 'navigation', label: 'Runner', hint: null, to: RUNNER_PATH },
  { id: 'nav-settings', kind: 'navigation', label: 'Configurações', hint: null, to: SETTINGS_PATH },
];

const LIST_ID = 'command-palette-list';
const optionId = (index: number) => `command-palette-option-${index}`;

function normalize(value: string): string {
  return value.toLowerCase().normalize('NFD').replace(/[\u0300-\u036f]/g, '');
}

/**
 * Cmd/Ctrl-K command palette (features 037 & 038): jump to a project or an app-level page, or run a
 * contributed command (novo projeto, novo card, batch actions). Focus is trapped while open and the
 * active option is announced via `aria-activedescendant` (FR-007).
 */
export function CommandPalette({ open, onClose }: Props) {
  const navigate = useNavigate();
  const { commands } = useShell();
  const projects = useQuery({ queryKey: queryKeys.projects, queryFn: api.listProjects, enabled: open });
  const [query, setQuery] = useState('');
  const [active, setActive] = useState(0);
  const inputRef = useRef<HTMLInputElement>(null);

  useEffect(() => {
    if (open) {
      setQuery('');
      setActive(0);
      inputRef.current?.focus();
    }
  }, [open]);

  const items = useMemo<PaletteItem[]>(() => {
    const projectItems: PaletteItem[] = (projects.data ?? []).map((p) => ({
      id: `project-${p.id}`,
      kind: 'project',
      label: p.name,
      hint: p.repo_url,
      to: projectPath(p.id),
    }));
    const actionItems: PaletteItem[] = commands.map((command) => ({
      id: `action-${command.id}`,
      kind: 'action',
      label: command.label,
      hint: command.hint ?? null,
      run: command.run,
    }));
    return [...actionItems, ...projectItems, ...NAV_ITEMS];
  }, [projects.data, commands]);

  const filtered = useMemo(() => {
    const needle = normalize(query.trim());
    if (!needle) return items;
    return items.filter(
      (item) => normalize(item.label).includes(needle) || normalize(item.hint ?? '').includes(needle),
    );
  }, [items, query]);

  if (!open) return null;

  const choose = (item: PaletteItem | undefined) => {
    if (!item) return;
    onClose();
    if (item.run) item.run();
    else if (item.to) void navigate(item.to);
  };

  const onKeyDown = (event: KeyboardEvent) => {
    if (event.key === 'Tab') {
      // Only the search input is focusable: keep focus inside the palette while it is open (FR-007).
      event.preventDefault();
      inputRef.current?.focus();
      return;
    }
    if (event.key === 'ArrowDown') {
      event.preventDefault();
      setActive((i) => Math.min(filtered.length - 1, i + 1));
    } else if (event.key === 'ArrowUp') {
      event.preventDefault();
      setActive((i) => Math.max(0, i - 1));
    } else if (event.key === 'Enter') {
      event.preventDefault();
      choose(filtered[active]);
    }
  };

  return (
    <Overlay onMouseDown={onClose}>
      <Panel
        role="dialog"
        aria-modal="true"
        aria-label="Paleta de comandos"
        onMouseDown={(event) => event.stopPropagation()}
        onKeyDown={onKeyDown}
      >
        <Search
          ref={inputRef}
          role="combobox"
          aria-expanded="true"
          aria-controls={LIST_ID}
          aria-activedescendant={filtered.length > 0 ? optionId(active) : undefined}
          value={query}
          placeholder="Ir para um projeto ou rodar um comando…"
          aria-label="Buscar e executar comandos"
          onChange={(event) => {
            setQuery(event.target.value);
            setActive(0);
          }}
        />
        <List id={LIST_ID} role="listbox" aria-label="Resultados">
          {filtered.length === 0 ? (
            <Empty>Nada encontrado</Empty>
          ) : (
            filtered.map((item, index) => (
              <Item
                key={item.id}
                id={optionId(index)}
                role="option"
                aria-selected={index === active}
                $active={index === active}
                onMouseEnter={() => setActive(index)}
                onMouseDown={(event) => {
                  event.preventDefault();
                  choose(item);
                }}
              >
                <span>{item.label}</span>
                {item.kind === 'project' && <Hint>{item.hint}</Hint>}
                {item.kind === 'action' && <Kind>comando</Kind>}
              </Item>
            ))
          )}
        </List>
      </Panel>
    </Overlay>
  );
}
