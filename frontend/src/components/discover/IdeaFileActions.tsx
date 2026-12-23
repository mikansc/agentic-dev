import { Eye, MoreHorizontal, Trash2 } from 'lucide-react';
import { useId, useRef, useState } from 'react';
import styled from 'styled-components';
import type { IdeaFile } from '../../types/api';
import { Button, DropdownItem, DropdownMenu, Muted } from '../ui';

const ActionsAnchor = styled.div`
  position: relative;
  display: inline-flex;
  flex-shrink: 0;
`;

const Reason = styled(Muted)`
  padding: ${({ theme }) => `${theme.space(1)} ${theme.space(2.5)}`};
`;

interface Props {
  file: IdeaFile;
  onView: (file: IdeaFile) => void;
  onDelete: (file: IdeaFile) => void;
  /** Why the file can no longer be deleted; null while it can. */
  deleteUnavailable: string | null;
}

/** The menu next to the name of a file of the context: what can be done with it. */
export function IdeaFileActions({ file, onView, onDelete, deleteUnavailable }: Props) {
  const [open, setOpen] = useState(false);
  const reasonId = useId();
  const trigger = useRef<HTMLButtonElement>(null);

  return (
    <ActionsAnchor>
      <Button
        ref={trigger}
        type="button"
        $variant="ghost"
        $size="icon"
        aria-haspopup="menu"
        aria-expanded={open}
        aria-label={`Ações de ${file.name}`}
        onClick={() => setOpen((value) => !value)}
      >
        <MoreHorizontal size={14} aria-hidden />
      </Button>
      <DropdownMenu
        open={open}
        onDismiss={() => setOpen(false)}
        triggerRef={trigger}
        label={`Ações de ${file.name}`}
        align="right"
        width={260}
      >
        <DropdownItem
          onClick={() => {
            // The item leaves with the menu: the viewer must remember the trigger that opened it, to give the focus back.
            trigger.current?.focus();
            setOpen(false);
            onView(file);
          }}
        >
          <Eye size={14} aria-hidden /> Visualizar
        </DropdownItem>
        {/* Unavailable, not disabled: it stays reachable by the arrows, so the reason is read, never guessed. */}
        <DropdownItem
          $danger
          aria-disabled={deleteUnavailable !== null ? true : undefined}
          aria-describedby={deleteUnavailable !== null ? reasonId : undefined}
          onClick={() => {
            if (deleteUnavailable !== null) return;
            trigger.current?.focus();
            setOpen(false);
            onDelete(file);
          }}
        >
          <Trash2 size={14} aria-hidden /> Excluir
        </DropdownItem>
        {deleteUnavailable !== null && <Reason id={reasonId}>{deleteUnavailable}</Reason>}
      </DropdownMenu>
    </ActionsAnchor>
  );
}
