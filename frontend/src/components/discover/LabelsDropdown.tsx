import { ChevronDown, Tag } from 'lucide-react';
import { useCallback, useEffect, useId, useRef, useState, type KeyboardEvent } from 'react';
import styled from 'styled-components';
import { CheckboxField, Popover, usePopoverDismiss } from '../ui';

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

const Menu = styled(Popover)`
  width: 280px;
  max-width: 100%;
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
  const trigger = useRef<HTMLButtonElement>(null);
  const menu = useRef<HTMLDivElement>(null);
  const menuId = useId();
  const atLimit = selected.length >= max;
  const summary = labelsSummary(selected.length);
  const close = useCallback(() => setOpen(false), []);
  const dismiss = usePopoverDismiss({ open, onDismiss: close, popoverRef: menu, triggerRef: trigger });

  useEffect(() => {
    if (open) menu.current?.querySelector<HTMLInputElement>('input:not(:disabled)')?.focus();
  }, [open]);

  // Ticking keeps the menu open, so several labels are chosen in one go.
  const onMenuKeyDown = (e: KeyboardEvent<HTMLDivElement>) => {
    dismiss.onKeyDown(e);
    if (e.defaultPrevented) return;
    if (e.key !== 'ArrowDown' && e.key !== 'ArrowUp') return;
    const boxes = [...(menu.current?.querySelectorAll<HTMLInputElement>('input:not(:disabled)') ?? [])];
    const index = boxes.indexOf(document.activeElement as HTMLInputElement);
    const step = e.key === 'ArrowDown' ? 1 : -1;
    e.preventDefault();
    boxes[(index + step + boxes.length) % boxes.length]?.focus();
  };

  return (
    <Wrapper>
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
        <Menu
          id={menuId}
          ref={menu}
          role="group"
          aria-label="Labels"
          $maxHeight="240px"
          onKeyDown={onMenuKeyDown}
        >
          {options.map((name) => {
            const checked = selected.includes(name);
            return (
              <CheckboxField
                key={name}
                label={name}
                checked={checked}
                disabled={atLimit && !checked}
                onChange={() => onToggle(name)}
              />
            );
          })}
        </Menu>
      )}
    </Wrapper>
  );
}
