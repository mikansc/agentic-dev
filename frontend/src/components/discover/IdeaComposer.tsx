import { useMutation, useQueryClient } from '@tanstack/react-query';
import { Download, Lightbulb } from 'lucide-react';
import { useRef, useState, type FormEvent } from 'react';
import { useLocation, useNavigate } from 'react-router';
import { queryKeys } from '../../hooks/useWebSocket';
import { discoverState, ideaPath } from '../../routes/paths';
import { api } from '../../services/api';
import { dispatchErrorMessage } from '../projects/repositoryErrors';
import { Button, ErrorText, Label, Muted, Panel, Row, Stack, TextArea } from '../ui';
import { AgentMissingNotice, useDiscoverAgentMissing } from './DiscoverNotices';
import { MAX_IDEA_LENGTH } from './ideaState';
import type { IdeaSource } from './ideaSources';
import { ImportIdeasModal } from './ImportIdeasModal';

/**
 * Registers a new idea `awaiting` its refinement: the agent is not called, so it needs neither a runner nor a
 * discover agent. Starting the refinement is a separate step on the idea's page.
 */
export function IdeaComposer({ projectId, sources }: { projectId: string; sources?: IdeaSource[] }) {
  const queryClient = useQueryClient();
  const navigate = useNavigate();
  const { search } = useLocation();
  const agentMissing = useDiscoverAgentMissing(projectId);
  const [text, setText] = useState('');
  const [importing, setImporting] = useState(false);
  // `isPending` reaches the render a tick late (the query client batches its notifications): a second click in
  // that gap would register the idea twice.
  const submitting = useRef(false);
  const create = useMutation({
    mutationFn: () => api.createIdea(projectId, text.trim()),
    onSuccess: (idea) => {
      queryClient.setQueryData(queryKeys.idea(idea.id), idea);
      void queryClient.invalidateQueries({ queryKey: queryKeys.ideas(projectId) });
      void navigate(ideaPath(projectId, idea.id), { state: discoverState(search) });
    },
    onSettled: () => {
      submitting.current = false;
    },
  });
  const length = text.trim().length;
  const disabled = length === 0 || length > MAX_IDEA_LENGTH || create.isPending;

  const submit = (e: FormEvent) => {
    e.preventDefault();
    if (disabled || submitting.current) return;
    submitting.current = true;
    create.mutate();
  };

  return (
    <Panel>
      <Stack as="form" $gap={3} onSubmit={submit}>
        <Label>
          Descreva sua ideia
          <TextArea
            $mono={false}
            rows={5}
            value={text}
            onChange={(e) => setText(e.target.value)}
            placeholder="Ex.: Quero que o time consiga exportar o relatório de vendas em PDF…"
          />
        </Label>
        <Muted>
          Em dois passos: 1. registre a ideia, sem acionar o agente; 2. na tela da ideia, inicie o refinamento quando
          estiver pronto.
        </Muted>
        {agentMissing && <AgentMissingNotice projectId={projectId} informative />}
        {length > MAX_IDEA_LENGTH && <ErrorText>O texto passa de {MAX_IDEA_LENGTH.toLocaleString('pt-BR')} caracteres.</ErrorText>}
        {create.error && <ErrorText role="alert">{dispatchErrorMessage(create.error)}</ErrorText>}
        <Row $justify="flex-end">
          <Button type="button" onClick={() => setImporting(true)}>
            <Download size={14} aria-hidden /> Importar ideias
          </Button>
          <Button type="submit" $variant="primary" disabled={disabled}>
            <Lightbulb size={14} aria-hidden /> Registrar ideia
          </Button>
        </Row>
      </Stack>
      {importing && (
        <ImportIdeasModal
          projectId={projectId}
          sources={sources}
          onClose={() => setImporting(false)}
          onImport={(imported) => {
            setText(imported);
            setImporting(false);
          }}
        />
      )}
    </Panel>
  );
}
