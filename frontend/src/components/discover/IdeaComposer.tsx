import { useMutation, useQueryClient } from '@tanstack/react-query';
import { Download, Lightbulb } from 'lucide-react';
import { useState, type FormEvent } from 'react';
import { useNavigate } from 'react-router';
import styled from 'styled-components';
import { useRunnerOnline } from '../../hooks/useRunnerOnline';
import { queryKeys } from '../../hooks/useWebSocket';
import { ideaPath } from '../../routes/paths';
import { api, errorCode, errorMessage } from '../../services/api';
import { Button, ErrorText, Label, Panel, Row, TextArea } from '../../styles/ui';
import { AgentMissingNotice, isAgentMissing, Notice, useDiscoverAgentMissing } from './DiscoverNotices';
import type { IdeaSource } from './ideaSources';
import { ImportIdeasModal } from './ImportIdeasModal';

export const MAX_IDEA_LENGTH = 20_000;

const Form = styled.form`
  display: flex;
  flex-direction: column;
  gap: ${({ theme }) => theme.space(3)};
  textarea { font-family: ${({ theme }) => theme.font.body}; font-size: 14px; }
`;

/** Starts a new idea: the text becomes the first message and the agent's first turn starts right away. */
export function IdeaComposer({ projectId, sources }: { projectId: string; sources?: IdeaSource[] }) {
  const queryClient = useQueryClient();
  const navigate = useNavigate();
  const online = useRunnerOnline(projectId);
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
  const disabled = length === 0 || length > MAX_IDEA_LENGTH || !online || missing || create.isPending;

  const submit = (e: FormEvent) => {
    e.preventDefault();
    if (!disabled) create.mutate();
  };

  return (
    <Panel>
      <Form onSubmit={submit}>
        <Label>
          Descreva sua ideia
          <TextArea
            rows={5}
            value={text}
            onChange={(e) => setText(e.target.value)}
            placeholder="Ex.: Quero que o time consiga exportar o relatório de vendas em PDF…"
          />
        </Label>
        {!online && <Notice role="status">Runner offline: conecte um runner ao projeto para iniciar o refinamento.</Notice>}
        {missing && <AgentMissingNotice projectId={projectId} />}
        {length > MAX_IDEA_LENGTH && <ErrorText>O texto passa de {MAX_IDEA_LENGTH.toLocaleString('pt-BR')} caracteres.</ErrorText>}
        {create.error && !isAgentMissing(create.error) && (
          <ErrorText role="alert">
            {errorCode(create.error) === 'runner_offline' ? 'Runner offline.' : errorMessage(create.error)}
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
      </Form>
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
