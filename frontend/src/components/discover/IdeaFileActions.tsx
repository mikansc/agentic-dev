import { Eye, MoreHorizontal } from 'lucide-react';
import { useRef, useState } from 'react';
import styled from 'styled-components';
import type { IdeaFile } from '../../types/api';
import { Button, DropdownItem, DropdownMenu } from '../ui';

const ActionsAnchor = styled.div`
  position: relative;
  display: inline-flex;
  flex-shrink: 0;
`;

interface Props {
  file: IdeaFile;
  onView: (file: IdeaFile) => void;
}

/** The menu next to the name of a file of the context: what can be done with it. */
export function IdeaFileActions({ file, onView }: Props) {
  const [open, setOpen] = useState(false);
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
        width={200}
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
      </DropdownMenu>
    </ActionsAnchor>
  );
}
