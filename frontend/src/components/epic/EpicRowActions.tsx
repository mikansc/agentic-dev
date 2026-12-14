import { Archive, MoreHorizontal } from 'lucide-react';
import { useRef, useState } from 'react';
import styled from 'styled-components';
import type { EpicSummary } from '../../types/api';
import { Button, DropdownItem, DropdownMenu } from '../ui';
import { ArchiveDialog } from './ArchiveDialog';
import { ARCHIVE_IN_REVIEW_TEXT } from './EpicActions';

const ActionsAnchor = styled.div`
  position: relative;
  display: inline-flex;
`;

/** Row menu of the active epic list; archiving opens the same dialog used by the epic header. */
export function EpicRowActions({ epic }: { epic: EpicSummary }) {
  const [open, setOpen] = useState(false);
  const [archiving, setArchiving] = useState(false);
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
        aria-label={`Mais ações de ${epic.title}`}
        onClick={() => setOpen((value) => !value)}
      >
        <MoreHorizontal size={14} />
      </Button>
      <DropdownMenu
        open={open}
        onDismiss={() => setOpen(false)}
        triggerRef={trigger}
        label={`Ações de ${epic.title}`}
        align="right"
      >
        <DropdownItem
          disabled={epic.product_in_review}
          title={epic.product_in_review ? ARCHIVE_IN_REVIEW_TEXT : undefined}
          onClick={() => {
            // The item leaves with the menu: the dialog must remember the trigger that opened it.
            trigger.current?.focus();
            setOpen(false);
            setArchiving(true);
          }}
        >
          <Archive size={14} /> Arquivar
        </DropdownItem>
      </DropdownMenu>
      {archiving && <ArchiveDialog epic={epic} onClose={() => setArchiving(false)} />}
    </ActionsAnchor>
  );
}
