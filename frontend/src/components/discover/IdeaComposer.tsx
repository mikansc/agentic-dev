import { useMutation, useQueryClient } from '@tanstack/react-query';
import { Download, Lightbulb } from 'lucide-react';
import { useState, type FormEvent } from 'react';
import { useNavigate } from 'react-router';
import { queryKeys } from '../../hooks/useWebSocket';
import { ideaPath } from '../../routes/paths';
import { api, errorCode } from '../../services/api';
import { dispatchErrorMessage } from '../projects/repositoryErrors';
import { Button, ErrorText, Label, Panel, Row, Stack, TextArea } from '../ui';
import { AgentMissingNotice, isAgentMissing, useDiscoverAgentMissing } from './DiscoverNotices';
import type { IdeaSource } from './ideaSources';
import { ImportIdeasModal } from './ImportIdeasModal';

export const MAX_IDEA_LENGTH = 20_000;

/** Starts a new idea: the text becomes the first message and the agent's first turn starts right away. */
export function IdeaComposer({ projectId, sources }: { projectId: string; sources?: IdeaSource[] }) {
  const queryClient = useQueryClient();
  const navigate = useNavigate();
  const agentMissing = useDiscoverAgentMissing(projectId);
  const [text, setText] = useState('');
  const [importing, setImporting] = useState(false);
  const create = useMutation({
    mutationFn: () => api.createIdea(projectId, text.trim()),
    onSuccess: (idea) => {
      queryClient.setQueryData(queryKeys.idea(idea.id), idea);
      void queryClient.invalidateQueries({ queryKey: queryKeys.ideas(projectId) });
      void navigate(ideaPath(projectId, idea.id));
    },
  });
  const missing = agentMissing || isAgentMissing(create.error);
  const length = text.trim().length;
  const disabled = length === 0 || length > MAX_IDEA_LENGTH || missing || create.isPending;

  const submit = (e: FormEvent) => {
    e.preventDefault();
    if (!disabled) create.mutate();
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
        {missing && <AgentMissingNotice projectId={projectId} />}
        {length > MAX_IDEA_LENGTH && <ErrorText>O texto passa de {MAX_IDEA_LENGTH.toLocaleString('pt-BR')} caracteres.</ErrorText>}
        {create.error && !isAgentMissing(create.error) && (
          <ErrorText role="alert">
            {errorCode(create.error) === 'runner_offline' ? 'Runner offline.' : dispatchErrorMessage(create.error)}
          </ErrorText>
        )}
        <Row $justify="flex-end">
          <Button type="button" onClick={() => setImporting(true)}>
            <Download size={14} aria-hidden /> Importar ideias
          </Button>
          <Button type="submit" $variant="primary" disabled={disabled}>
            <Lightbulb size={14} aria-hidden /> Iniciar refinamento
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
