import { useMutation, useQueryClient } from '@tanstack/react-query';
import { Tag } from 'lucide-react';
import { useCallback, useId, useRef, useState, type FocusEvent, type KeyboardEvent } from 'react';
import { queryKeys } from '../../hooks/useWebSocket';
import { api } from '../../services/api';
import type { Agent } from '../../types/api';
import { Button, ErrorText, MenuAnchor, Muted, Popover, usePopoverDismiss } from '../ui';
import { AgentTagPicker } from './AgentTagPicker';

/**
 * Quick tag shortcut of a catalog item (epic b88e5fc2, D7): a button that opens a popover with the same
 * `AgentTagPicker` of the form. Every add, removal or quick creation goes out at once as a `PATCH` with
 * `tag_ids` (which never bumps the agent version) and the popover stays open for batch triage. There is no
 * "Salvar": while requests are in flight the popover shows the draft; when the last one settles, the
 * catalog (the confirmed state) takes over again, so a failure reverts the draft and shows the error.
 */
export function AgentTagQuickEdit({ agent, projectId }: { agent: Agent; projectId: string }) {
  const queryClient = useQueryClient();
  const [open, setOpen] = useState(false);
  const [draft, setDraft] = useState<string[] | null>(null);
  const [pending, setPending] = useState(0);
  const [error, setError] = useState<string | null>(null);
  const trigger = useRef<HTMLButtonElement>(null);
  const popover = useRef<HTMLDivElement>(null);
  const dialogId = useId();

  const settle = useCallback(() => {
    setPending((count) => {
      if (count <= 1) setDraft(null);
      return Math.max(count - 1, 0);
    });
  }, []);

  const save = useMutation({
    // One queue per agent: the requests go out in the order of the clicks, so the last one wins.
    scope: { id: `agent-tags-${agent.id}` },
    mutationFn: (tagIds: string[]) => api.updateAgent(projectId, agent.id, { tag_ids: tagIds }),
    onSuccess: (updated) => {
      queryClient.setQueryData<Agent[]>(queryKeys.agents(projectId), (agents) =>
        agents?.map((item) => (item.id === agent.id ? { ...item, tags: updated.tags } : item)),
      );
      void queryClient.invalidateQueries({ queryKey: queryKeys.agentTags });
    },
    onError: () => {
      setError(`Não foi possível salvar as tags de ${agent.name}. Tente novamente.`);
      void queryClient.invalidateQueries({ queryKey: queryKeys.agents(projectId) });
    },
    onSettled: settle,
  });

  const close = useCallback(() => setOpen(false), []);
  const dismiss = usePopoverDismiss({ open, onDismiss: close, popoverRef: popover, triggerRef: trigger });

  const confirmed = agent.tags.map((tag) => tag.id);
  const value = draft ?? confirmed;

  const change = (tagIds: string[]) => {
    setError(null);
    setDraft(tagIds);
    setPending((count) => count + 1);
    save.mutate(tagIds);
  };

  // Tab walks through the picker and the remove buttons; the popover only closes when focus leaves it.
  const onKeyDown = (event: KeyboardEvent<HTMLDivElement>) => {
    if (event.key !== 'Tab') dismiss.onKeyDown(event);
  };
  const onBlur = (event: FocusEvent<HTMLDivElement>) => {
    const next = event.relatedTarget;
    if (next instanceof Node && (popover.current?.contains(next) || trigger.current?.contains(next))) return;
    if (next) close();
  };

  const toggle = () => {
    if (open) return close();
    setOpen(true);
    // The picker mounts with the popover: focus its search field on the next frame.
    requestAnimationFrame(() => popover.current?.querySelector('input')?.focus());
  };

  return (
    <MenuAnchor>
      <Button
        ref={trigger}
        type="button"
        $variant="ghost"
        aria-haspopup="dialog"
        aria-expanded={open}
        aria-controls={open ? dialogId : undefined}
        aria-label={`Editar tags de ${agent.name}`}
        onClick={toggle}
      >
        <Tag size={14} />
      </Button>
      {open && (
        <Popover
          id={dialogId}
          ref={popover}
          role="dialog"
          aria-label={`Tags de ${agent.name}`}
          aria-busy={pending > 0}
          $align="right"
          $width={300}
          $maxHeight="360px"
          onKeyDown={onKeyDown}
          onBlur={onBlur}
        >
          <AgentTagPicker value={value} onChange={change} knownTags={agent.tags} />
          {pending > 0 && <Muted role="status">Salvando…</Muted>}
          {error && <ErrorText role="alert">{error}</ErrorText>}
        </Popover>
      )}
    </MenuAnchor>
  );
}
