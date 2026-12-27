import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { ArrowLeft, Check } from 'lucide-react';
import { useState, type FormEvent } from 'react';
import { Navigate, useLocation, useNavigate, useParams } from 'react-router';
import { useProjectContext } from '../components/layout/ProjectContext';
import { defaultBoard, useBoards } from '../hooks/useBoards';
import { useDocumentTitle } from '../hooks/useDocumentTitle';
import { queryKeys } from '../hooks/useWebSocket';
import { epicPath, ideaPath, SECTION_LABELS } from '../routes/paths';
import { api, errorCode, errorMessage } from '../services/api';
import {
  Button,
  ErrorText,
  Input,
  InsetCard,
  Label,
  LoadingState,
  Markdown,
  Muted,
  Panel,
  Row,
  SectionHeader,
  Select,
  Stack,
  Tabs,
  TextArea,
} from '../components/ui';
import type { Idea, IdeaDraft } from '../types/api';

const CONFIRM_ERRORS: Record<string, string> = {
  no_draft: 'Não há PRD gerado para esta ideia. Volte ao chat e feche a ideia.',
  turn_in_progress: 'O agente ainda está trabalhando nesta ideia. Aguarde o fim do turno.',
  idea_not_refining: 'Esta ideia não está mais em refinamento.',
};

function PrdReview({ idea, draft }: { idea: Idea; draft: IdeaDraft }) {
  const navigate = useNavigate();
  const { state } = useLocation();
  const queryClient = useQueryClient();
  const boards = useBoards(idea.project_id);
  const [title, setTitle] = useState(draft.title);
  const [objective, setObjective] = useState(draft.objective);
  const [prd, setPrd] = useState(draft.prd);
  const [chosenBoardId, setChosenBoardId] = useState<string | null>(null);
  const [tab, setTab] = useState<'edit' | 'preview'>('edit');
  const chat = ideaPath(idea.project_id, idea.id);
  const showBoardSelect = idea.epic_id === null;
  const boardId = chosenBoardId ?? defaultBoard(boards.data)?.id ?? '';

  const confirm = useMutation({
    mutationFn: () =>
      api.confirmIdea(idea.id, {
        title: title.trim(),
        objective: objective.trim(),
        prd,
        ...(showBoardSelect && boardId ? { board_id: boardId } : {}),
      }),
    onSuccess: ({ idea: closed, epic_id }) => {
      // Leave first: the closed idea would otherwise redirect this page back to the chat.
      void navigate(epicPath(idea.project_id, epic_id));
      queryClient.setQueryData(queryKeys.idea(closed.id), closed);
      void queryClient.invalidateQueries({ queryKey: queryKeys.ideas(idea.project_id) });
      void queryClient.invalidateQueries({ queryKey: queryKeys.epics(idea.project_id) });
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
      <Stack as="form" $gap={3} onSubmit={submit} aria-label="Revisão do PRD">
        <SectionHeader title="Revisar PRD" />
        <Muted>Ajuste o título, o objetivo e o PRD. Ao criar o épico, o PRD fica aprovado por você.</Muted>
        <Label>
          Título
          <Input value={title} onChange={(e) => setTitle(e.target.value)} />
        </Label>
        {showBoardSelect && (
          <Label>
            Quadro dos cards
            <Select
              $fullWidth
              value={boardId}
              onChange={(e) => setChosenBoardId(e.target.value)}
              disabled={!boards.data}
            >
              {(boards.data ?? []).map((board) => (
                <option key={board.id} value={board.id}>
                  {board.name}
                  {board.is_default ? ' (padrão)' : ''}
                </option>
              ))}
            </Select>
          </Label>
        )}
        <Label>
          Objetivo
          <TextArea rows={3} $mono={false} value={objective} onChange={(e) => setObjective(e.target.value)} />
        </Label>
        <Tabs
          label="Modo do PRD"
          panelId="prd-panel"
          active={tab}
          onChange={(id) => setTab(id === 'preview' ? 'preview' : 'edit')}
          tabs={[
            {
              id: 'edit',
              label: 'Editar',
              content: <TextArea aria-label="PRD" rows={22} value={prd} onChange={(e) => setPrd(e.target.value)} />,
            },
            {
              id: 'preview',
              label: 'Visualizar',
              content: (
                <InsetCard data-testid="prd-preview" $minHeight={320}>
                  <Markdown>{prd}</Markdown>
                </InsetCard>
              ),
            },
          ]}
        />
        {confirm.error && <ErrorText role="alert">{(code && CONFIRM_ERRORS[code]) || errorMessage(confirm.error)}</ErrorText>}
        <Row $justify="space-between">
          <Button type="button" onClick={() => void navigate(chat, { state })}>
            <ArrowLeft size={14} aria-hidden /> Voltar ao chat
          </Button>
          <Button type="submit" $variant="primary" disabled={!valid || confirm.isPending}>
            <Check size={14} aria-hidden /> Criar épico
          </Button>
        </Row>
      </Stack>
    </Panel>
  );
}

/** Editable review of the PRD the agent drafted, before it becomes an epic. */
export function IdeaReviewPage() {
  const { project } = useProjectContext();
  const location = useLocation();
  const { ideaId = '' } = useParams();
  const idea = useQuery({ queryKey: queryKeys.idea(ideaId), queryFn: () => api.getIdea(ideaId) });
  useDocumentTitle('Revisar PRD', SECTION_LABELS.discover, project.name);

  if (idea.isLoading) return <LoadingState label="Carregando ideia…" />;
  if (idea.error || !idea.data) return <ErrorText role="alert">{errorMessage(idea.error)}</ErrorText>;
  const { draft } = idea.data;
  // Nothing to review (no PRD yet, or the idea already left refinement): back to the conversation.
  if (!draft || idea.data.status !== 'refining') return <Navigate replace to={ideaPath(project.id, ideaId)} state={location.state} />;
  return <PrdReview key={`${idea.data.id}:${draft.drafted_at}`} idea={idea.data} draft={draft} />;
}
