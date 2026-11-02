import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { MessagesSquare, Plus } from 'lucide-react';
import { useEffect, useState, type FormEvent } from 'react';
import { Link, useSearchParams } from 'react-router';
import styled from 'styled-components';
import { defaultBoard, useBoards } from '../../hooks/useBoards';
import { useProjectPhases } from '../../hooks/useProjectPhases';
import { useSlotQueue } from '../../hooks/useSlotQueue';
import { queryKeys } from '../../hooks/useWebSocket';
import { ideaPath, type DeliveriesTab } from '../../routes/paths';
import { api, errorMessage } from '../../services/api';
import { Button, ErrorText, Input, Label, Muted, Panel, Row, TextArea } from '../../styles/ui';
import { EXECUTION, type Delivery, type DeliveryPhase, type TaskCard } from '../../types/api';
import { Board } from '../kanban/Board';
import { DeliveryActions } from './DeliveryActions';
import { DeliveryHistory } from './DeliveryHistory';
import { DeliveryReport } from './DeliveryReport';
import { PhaseStepper } from './PhaseStepper';
import { StageEditor } from './StageEditor';
import { authorLabel } from '../../services/authorship';

const Layout = styled.div`
  display: grid;
  /* minmax(0, …) keeps the wide Kanban board from stretching the panel past the screen. */
  grid-template-columns: 260px minmax(0, 1fr);
  gap: ${({ theme }) => theme.space(4)};
  align-items: start;
  @media (max-width: 900px) { grid-template-columns: minmax(0, 1fr); }
`;

const List = styled.ul`
  list-style: none;
  margin: 0;
  padding: 0;
  display: flex;
  flex-direction: column;
  gap: 4px;
`;

const Item = styled.button<{ $active: boolean }>`
  width: 100%;
  text-align: left;
  padding: 8px 10px;
  border-radius: ${({ theme }) => theme.radii.sm};
  border: 1px solid ${({ $active, theme }) => ($active ? theme.colors.primary : 'transparent')};
  background: ${({ $active, theme }) => ($active ? theme.colors.primaryMuted : 'transparent')};
  cursor: pointer;
  display: flex;
  flex-direction: column;
  &:hover { background: ${({ theme }) => theme.colors.surfaceRaised}; }
`;

const Reason = styled(Muted)`
  display: -webkit-box;
  -webkit-line-clamp: 2;
  -webkit-box-orient: vertical;
  overflow: hidden;
`;

const SourceLink = styled(Link)`
  display: inline-flex;
  align-items: center;
  gap: 4px;
  margin-top: 4px;
  font-size: 12px;
  color: ${({ theme }) => theme.colors.primary};
`;

const Form = styled.form`
  display: flex;
  flex-direction: column;
  gap: 8px;
  margin-top: 12px;
`;

function NewDelivery({ projectId, onCreated }: { projectId: string; onCreated: (id: string) => void }) {
  const queryClient = useQueryClient();
  const [title, setTitle] = useState('');
  const [objective, setObjective] = useState('');
  const create = useMutation({
    mutationFn: () => api.createDelivery(projectId, { title, objective }),
    onSuccess: (delivery) => {
      setTitle('');
      setObjective('');
      void queryClient.invalidateQueries({ queryKey: queryKeys.deliveries(projectId) });
      // A new active delivery locks phase editing.
      void queryClient.invalidateQueries({ queryKey: queryKeys.phases(projectId) });
      onCreated(delivery.id);
    },
  });
  const submit = (e: FormEvent) => {
    e.preventDefault();
    if (title.trim()) create.mutate();
  };
  return (
    <Form onSubmit={submit}>
      <Label>
        Título da entrega
        <Input value={title} onChange={(e) => setTitle(e.target.value)} placeholder="Ex.: Autenticação via GitHub" />
      </Label>
      <Label>
        Objetivo
        <TextArea rows={3} value={objective} onChange={(e) => setObjective(e.target.value)} />
      </Label>
      {create.error && <ErrorText>{errorMessage(create.error)}</ErrorText>}
      <Button $variant="primary" type="submit" disabled={!title.trim() || create.isPending}>
        <Plus size={14} /> Nova entrega
      </Button>
    </Form>
  );
}

function DeliveryDetail({ projectId, deliveryId, onOpenCard }: { projectId: string; deliveryId: string; onOpenCard: (c: TaskCard) => void }) {
  const delivery = useQuery({
    queryKey: queryKeys.delivery(projectId, deliveryId),
    queryFn: () => api.getDelivery(projectId, deliveryId),
  });
  const { phases, nameOf } = useProjectPhases(projectId);
  const { positionOfStage } = useSlotQueue(projectId);
  const [selected, setSelected] = useState<DeliveryPhase | null>(null);
  const current = delivery.data?.phase;
  useEffect(() => setSelected(null), [current, deliveryId]);

  if (delivery.isLoading) return <Muted>Carregando…</Muted>;
  if (delivery.error || !delivery.data) return <ErrorText>{errorMessage(delivery.error)}</ErrorText>;
  const d = delivery.data;
  const phase = selected ?? d.phase;
  const stage = d.stages.find((s) => s.phase === phase);

  return (
    <Panel style={{ display: 'flex', flexDirection: 'column', gap: 16 }}>
      <Row $justify="space-between" style={{ alignItems: 'flex-start' }}>
        <div>
          <h2 style={{ margin: 0 }}>{d.title}</h2>
          {d.objective && <Muted>{d.objective}</Muted>}
          {d.source_idea_id && (
            <div>
              <SourceLink to={ideaPath(projectId, d.source_idea_id)}>
                <MessagesSquare size={13} aria-hidden /> Ver conversa de origem
              </SourceLink>
            </div>
          )}
        </div>
        <DeliveryActions delivery={d} />
      </Row>
      <PhaseStepper
        phases={phases}
        current={d.phase}
        selected={phase}
        onSelect={setSelected}
        stages={d.stages}
        queuePositionOf={(p) => positionOfStage(d.id, p)}
      />
      {phase === EXECUTION ? (
        <>
          <DeliveryBoard projectId={projectId} delivery={d} onOpenCard={onOpenCard} />
          <h3 style={{ margin: 0 }}>Histórico de cards</h3>
          <DeliveryHistory deliveryId={d.id} onOpenCard={onOpenCard} />
        </>
      ) : stage ? (
        <StageEditor key={stage.id} delivery={d} stage={stage} editable={phase === d.phase} />
      ) : (
        <Muted>A fase {nameOf(phase)} ainda não começou.</Muted>
      )}
    </Panel>
  );
}

function formatDate(iso: string | null): string {
  return iso ? new Date(iso).toLocaleString('pt-BR', { dateStyle: 'short', timeStyle: 'short' }) : '';
}

interface Props {
  projectId: string;
  /** Which list is shown; the page keeps it in the URL. */
  tab: DeliveriesTab;
  onOpenCard: (card: TaskCard) => void;
}

export function DeliveriesView({ projectId, tab, onOpenCard }: Props) {
  const deliveries = useQuery({ queryKey: queryKeys.deliveries(projectId), queryFn: () => api.listDeliveries(projectId) });
  const archived = useQuery({
    queryKey: queryKeys.archivedDeliveries(projectId),
    queryFn: () => api.listArchivedDeliveries(projectId),
  });
  // "Ver Entrega" links (Discover) open the list with ?delivery=<id> selected.
  const [searchParams] = useSearchParams();
  const [selected, setSelected] = useState<string | null>(() => searchParams.get('delivery'));
  const linked = searchParams.get('delivery');
  useEffect(() => {
    if (linked) setSelected(linked);
  }, [linked]);
  const list = (tab === 'active' ? deliveries.data : archived.data) ?? [];
  // Falls back to the first item when the selection left the list (archived or deleted).
  const current = list.find((d) => d.id === selected) ?? list[0] ?? null;

  return (
    <Layout>
      <Panel>
        <List aria-label={tab === 'active' ? 'Entregas ativas' : 'Entregas arquivadas'}>
          {list.map((d) => (
            <li key={d.id}>
              <Item $active={d.id === current?.id} onClick={() => setSelected(d.id)}>
                <span>{d.title}</span>
                {tab === 'active' ? (
                  <Muted>{d.phase_name}</Muted>
                ) : (
                  <>
                    <Muted>
                      {formatDate(d.archived_at)} · {authorLabel(d.archived_by, d.archived_by_legacy)}
                    </Muted>
                    <Reason>{d.archive_reason}</Reason>
                  </>
                )}
              </Item>
            </li>
          ))}
          {tab === 'active' && deliveries.data?.length === 0 && <Muted>Nenhuma entrega ainda.</Muted>}
          {tab === 'archive' && archived.data?.length === 0 && <Muted>Nenhuma entrega arquivada.</Muted>}
        </List>
        {tab === 'active' && <NewDelivery projectId={projectId} onCreated={setSelected} />}
      </Panel>
      {current && tab === 'archive' ? (
        <DeliveryReport projectId={projectId} deliveryId={current.id} />
      ) : current ? (
        <DeliveryDetail projectId={projectId} deliveryId={current.id} onOpenCard={onOpenCard} />
      ) : (
        <Panel>
          <Muted>
            {tab === 'active'
              ? 'Crie uma entrega para iniciar o fluxo Discovery → Execução.'
              : 'Entregas arquivadas aparecem aqui.'}
          </Muted>
        </Panel>
      )}
    </Layout>
  );
}

/** The delivery's cards on their board: the one they were created on, else the project's default (feature 026). */
function DeliveryBoard({
  projectId,
  delivery,
  onOpenCard,
}: {
  projectId: string;
  delivery: Delivery;
  onOpenCard: (card: TaskCard) => void;
}) {
  const boards = useBoards(projectId);
  const boardId = delivery.cards[0]?.board_id ?? defaultBoard(boards.data)?.id;
  if (!boardId) return <Muted>Carregando quadro…</Muted>;
  return <Board projectId={projectId} boardId={boardId} deliveryId={delivery.id} onOpenCard={onOpenCard} />;
}

