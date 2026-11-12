import { ChevronDown, Tag } from 'lucide-react';
import { useEffect, useId, useRef, useState, type KeyboardEvent } from 'react';
import styled from 'styled-components';

const Wrapper = styled.div`
  position: relative;
  display: flex;
  flex-direction: column;
  gap: 4px;
  font-size: 12px;
  color: ${({ theme }) => theme.colors.textMuted};
`;

// Same look as the project selector of the navbar (ProjectSwitcher).
const Trigger = styled.button`
  display: inline-flex;
  align-items: center;
  gap: 8px;
  width: 100%;
  padding: 8px 10px;
  border-radius: ${({ theme }) => theme.radii.sm};
  border: 1px solid ${({ theme }) => theme.colors.border};
  background: ${({ theme }) => theme.colors.surfaceRaised};
  color: ${({ theme }) => theme.colors.text};
  font-size: 14px;
  cursor: pointer;
  &:hover { border-color: ${({ theme }) => theme.colors.primary}; }
  svg { flex-shrink: 0; }
`;

const Summary = styled.span`
  flex: 1;
  min-width: 0;
  text-align: left;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
`;

const Menu = styled.div`
  position: absolute;
  top: calc(100% + 6px);
  left: 0;
  z-index: 40;
  width: 280px;
  max-width: 100%;
  max-height: 240px;
  overflow-y: auto;
  padding: 4px;
  display: flex;
  flex-direction: column;
  background: ${({ theme }) => theme.colors.surface};
  border: 1px solid ${({ theme }) => theme.colors.border};
  border-radius: ${({ theme }) => theme.radii.md};
  box-shadow: ${({ theme }) => theme.shadow};
`;

const Option = styled.label`
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 8px 10px;
  border-radius: ${({ theme }) => theme.radii.sm};
  font-size: 13px;
  color: ${({ theme }) => theme.colors.text};
  overflow-wrap: anywhere;
  cursor: pointer;
  &:hover, &:focus-within { background: ${({ theme }) => theme.colors.surfaceRaised}; }
  &:has(input:disabled) { cursor: default; color: ${({ theme }) => theme.colors.textMuted}; }
`;

export function labelsSummary(count: number): string {
  if (count === 0) return 'Nenhuma label selecionada';
  return count === 1 ? '1 label selecionada' : `${count} labels selecionadas`;
}

interface LabelsDropdownProps {
  options: string[];
  selected: string[];
  onToggle: (name: string) => void;
  /** Past this many, the labels not selected are disabled. */
  max: number;
}

/** Multiple choice of labels: the trigger shows how many are selected, the menu lists them with checkboxes. */
export function LabelsDropdown({ options, selected, onToggle, max }: LabelsDropdownProps) {
  const [open, setOpen] = useState(false);
  const wrapper = useRef<HTMLDivElement>(null);
  const trigger = useRef<HTMLButtonElement>(null);
  const menu = useRef<HTMLDivElement>(null);
  const menuId = useId();
  const atLimit = selected.length >= max;
  const summary = labelsSummary(selected.length);

  useEffect(() => {
    if (!open) return undefined;
    menu.current?.querySelector<HTMLInputElement>('input:not(:disabled)')?.focus();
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

  // Ticking keeps the menu open, so several labels are chosen in one go.
  const onMenuKeyDown = (e: KeyboardEvent) => {
    const boxes = [...(menu.current?.querySelectorAll<HTMLInputElement>('input:not(:disabled)') ?? [])];
    const index = boxes.indexOf(document.activeElement as HTMLInputElement);
    if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
      e.preventDefault();
      const step = e.key === 'ArrowDown' ? 1 : -1;
      boxes[(index + step + boxes.length) % boxes.length]?.focus();
    } else if (e.key === 'Escape') {
      // The menu closes before the modal around it.
      e.preventDefault();
      e.stopPropagation();
      close(true);
    } else if (e.key === 'Tab') {
      close(false);
    }
  };

  return (
    <Wrapper ref={wrapper}>
      <span aria-hidden>Labels</span>
      <Trigger
        ref={trigger}
        type="button"
        aria-haspopup="true"
        aria-expanded={open}
        aria-controls={open ? menuId : undefined}
        aria-label={`Labels: ${summary}`}
        title={selected.join(', ') || summary}
        onClick={() => setOpen((o) => !o)}
      >
        <Tag size={14} aria-hidden />
        <Summary>{summary}</Summary>
        <ChevronDown size={14} aria-hidden />
      </Trigger>
      {open && (
        <Menu id={menuId} ref={menu} role="group" aria-label="Labels" onKeyDown={onMenuKeyDown}>
          {options.map((name) => {
            const checked = selected.includes(name);
            return (
              <Option key={name}>
                <input
                  type="checkbox"
                  checked={checked}
                  disabled={atLimit && !checked}
                  onChange={() => onToggle(name)}
                />
                {name}
              </Option>
            );
          })}
        </Menu>
      )}
    </Wrapper>
  );
}
