import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { ArrowLeft, Check } from 'lucide-react';
import { useState, type FormEvent } from 'react';
import { Navigate, useNavigate, useParams } from 'react-router';
import styled from 'styled-components';
import { Markdown } from '../components/common/Markdown';
import { useProjectContext } from '../components/layout/ProjectLayout';
import { useDocumentTitle } from '../hooks/useDocumentTitle';
import { queryKeys } from '../hooks/useWebSocket';
import { deliveryPath, ideaPath, SECTION_LABELS } from '../routes/paths';
import { api, errorCode, errorMessage } from '../services/api';
import { Button, ErrorText, Input, Label, Muted, Panel, Row, TextArea } from '../styles/ui';
import type { Idea, IdeaDraft } from '../types/api';

const Form = styled.form`
  display: flex;
  flex-direction: column;
  gap: ${({ theme }) => theme.space(3)};
  max-width: 900px;
`;

const Tabs = styled.div`
  display: flex;
  gap: 4px;
  border-bottom: 1px solid ${({ theme }) => theme.colors.border};
`;

const Tab = styled.button`
  padding: 6px 12px;
  margin-bottom: -1px;
  border: none;
  border-bottom: 2px solid transparent;
  background: transparent;
  color: ${({ theme }) => theme.colors.textMuted};
  cursor: pointer;
  &[aria-selected='true'] {
    border-bottom-color: ${({ theme }) => theme.colors.primary};
    color: ${({ theme }) => theme.colors.text};
  }
`;

const Preview = styled.div`
  min-height: 320px;
  padding: 12px;
  border: 1px solid ${({ theme }) => theme.colors.border};
  border-radius: ${({ theme }) => theme.radii.sm};
  background: ${({ theme }) => theme.colors.bg};
`;

const CONFIRM_ERRORS: Record<string, string> = {
  no_draft: 'Não há PRD gerado para esta ideia. Volte ao chat e feche a ideia.',
  turn_in_progress: 'O agente ainda está trabalhando nesta ideia. Aguarde o fim do turno.',
  idea_not_refining: 'Esta ideia não está mais em refinamento.',
};

function PrdReview({ idea, draft }: { idea: Idea; draft: IdeaDraft }) {
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const [title, setTitle] = useState(draft.title);
  const [objective, setObjective] = useState(draft.objective);
  const [prd, setPrd] = useState(draft.prd);
  const [tab, setTab] = useState<'edit' | 'preview'>('edit');
  const chat = ideaPath(idea.project_id, idea.id);

  const confirm = useMutation({
    mutationFn: () => api.confirmIdea(idea.id, { title: title.trim(), objective: objective.trim(), prd }),
    onSuccess: ({ idea: closed, delivery_id }) => {
      // Leave first: the closed idea would otherwise redirect this page back to the chat.
      void navigate(deliveryPath(idea.project_id, delivery_id));
      queryClient.setQueryData(queryKeys.idea(closed.id), closed);
      void queryClient.invalidateQueries({ queryKey: queryKeys.ideas(idea.project_id) });
      void queryClient.invalidateQueries({ queryKey: queryKeys.deliveries(idea.project_id) });
      void queryClient.invalidateQueries({ queryKey: queryKeys.phases(idea.project_id) });
    },
  });
  const valid = title.trim().length > 0 && prd.trim().length > 0;
  const submit = (e: FormEvent) => {
    e.preventDefault();
    if (valid && !confirm.isPending) confirm.mutate();
  };
  const code = errorCode(confirm.error);

  return (
    <Panel>
      <Form onSubmit={submit} aria-label="Revisão do PRD">
        <h2 style={{ margin: 0, fontSize: 18 }}>Revisar PRD</h2>
        <Muted>Ajuste o título, o objetivo e o PRD. Ao criar a Entrega, o PRD vira o rascunho da primeira fase.</Muted>
        <Label>
          Título
          <Input value={title} onChange={(e) => setTitle(e.target.value)} />
        </Label>
        <Label>
          Objetivo
          <TextArea rows={3} value={objective} onChange={(e) => setObjective(e.target.value)} />
        </Label>
        <div>
          <Tabs role="tablist" aria-label="Modo do PRD">
            <Tab type="button" role="tab" aria-selected={tab === 'edit'} onClick={() => setTab('edit')}>
              Editar
            </Tab>
            <Tab type="button" role="tab" aria-selected={tab === 'preview'} onClick={() => setTab('preview')}>
              Visualizar
            </Tab>
          </Tabs>
          <div role="tabpanel" style={{ marginTop: 8 }}>
            {tab === 'edit' ? (
              <TextArea aria-label="PRD" rows={22} value={prd} onChange={(e) => setPrd(e.target.value)} />
            ) : (
              <Preview>
                <Markdown>{prd}</Markdown>
              </Preview>
            )}
          </div>
        </div>
        {confirm.error && <ErrorText role="alert">{(code && CONFIRM_ERRORS[code]) || errorMessage(confirm.error)}</ErrorText>}
        <Row $justify="space-between">
          <Button type="button" onClick={() => void navigate(chat)}>
            <ArrowLeft size={14} aria-hidden /> Voltar ao chat
          </Button>
          <Button type="submit" $variant="primary" disabled={!valid || confirm.isPending}>
            <Check size={14} aria-hidden /> Criar Entrega
          </Button>
        </Row>
      </Form>
    </Panel>
  );
}

/** Editable review of the PRD the agent drafted, before it becomes a delivery. */
export function IdeaReviewPage() {
  const { project } = useProjectContext();
  const { ideaId = '' } = useParams();
  const idea = useQuery({ queryKey: queryKeys.idea(ideaId), queryFn: () => api.getIdea(ideaId) });
  useDocumentTitle('Revisar PRD', SECTION_LABELS.discover, project.name);

  if (idea.isLoading) return <Muted>Carregando ideia…</Muted>;
  if (idea.error || !idea.data) return <ErrorText>{errorMessage(idea.error)}</ErrorText>;
  const { draft } = idea.data;
  // Nothing to review (no PRD yet, or the idea already left refinement): back to the conversation.
  if (!draft || idea.data.status !== 'refining') return <Navigate replace to={ideaPath(project.id, ideaId)} />;
  return <PrdReview key={`${idea.data.id}:${draft.drafted_at}`} idea={idea.data} draft={draft} />;
}
