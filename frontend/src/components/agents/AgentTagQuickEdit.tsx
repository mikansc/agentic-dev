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
  const pendingRef = useRef(0);
  const dialogId = useId();

  const settle = useCallback(() => {
    pendingRef.current = Math.max(pendingRef.current - 1, 0);
    setPending(pendingRef.current);
    if (pendingRef.current === 0) setDraft(null);
  }, []);

  const save = useMutation({
    // One queue per agent: the requests go out in the order of the clicks, so the last one wins.
    scope: { id: `agent-tags-${agent.id}` },
    mutationFn: (tagIds: string[]) => api.updateAgent(projectId, agent.id, { tag_ids: tagIds }),
    onSuccess: (updated) => {
      setError(null);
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

  const close = useCallback(() => {
    setOpen(false);
    setError(null);
  }, []);
  const dismiss = usePopoverDismiss({ open, onDismiss: close, popoverRef: popover, triggerRef: trigger });

  const confirmed = agent.tags.map((tag) => tag.id);
  const value = draft ?? confirmed;

  const change = (tagIds: string[]) => {
    setError(null);
    setDraft(tagIds);
    pendingRef.current += 1;
    setPending(pendingRef.current);
    save.mutate(tagIds);
  };

  // Tab walks through the picker and the remove buttons; the popover only closes when focus leaves it.
  const onKeyDown = (event: KeyboardEvent<HTMLElement>) => {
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
    // The picker mounts with the popover: focus its search field (or first enabled control when at the limit) on the next frame.
    requestAnimationFrame(() =>
      popover.current?.querySelector<HTMLElement>('input:not(:disabled), button:not(:disabled)')?.focus(),
    );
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
        onKeyDown={open ? onKeyDown : undefined}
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
