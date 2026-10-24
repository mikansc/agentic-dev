import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { Plus } from 'lucide-react';
import { useEffect, useState, type FormEvent } from 'react';
import styled from 'styled-components';
import { queryKeys } from '../../hooks/useWebSocket';
import { api, errorMessage } from '../../services/api';
import { Button, ErrorText, Input, Label, Muted, Panel, Row, TextArea } from '../../styles/ui';
import { PHASE_LABELS, type DeliveryPhase, type DeliverySummary, type TaskCard } from '../../types/api';
import { Board } from '../kanban/Board';
import { DeliveryActions } from './DeliveryActions';
import { DeliveryHistory } from './DeliveryHistory';
import { PhaseStepper } from './PhaseStepper';
import { StageEditor } from './StageEditor';

const Layout = styled.div`
  display: grid;
  grid-template-columns: 260px 1fr;
  gap: ${({ theme }) => theme.space(4)};
  align-items: start;
  @media (max-width: 900px) { grid-template-columns: 1fr; }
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

const Tabs = styled.div`
  display: flex;
  gap: 4px;
  margin-bottom: 12px;
`;

const Tab = styled.button<{ $active: boolean }>`
  flex: 1;
  padding: 6px 8px;
  border-radius: ${({ theme }) => theme.radii.sm};
  border: 1px solid ${({ $active, theme }) => ($active ? theme.colors.primary : theme.colors.border)};
  background: ${({ $active, theme }) => ($active ? theme.colors.primaryMuted : 'transparent')};
  cursor: pointer;
`;

const Reason = styled(Muted)`
  display: -webkit-box;
  -webkit-line-clamp: 2;
  -webkit-box-orient: vertical;
  overflow: hidden;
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
        </div>
        <DeliveryActions delivery={d} />
      </Row>
      <PhaseStepper current={d.phase} selected={phase} onSelect={setSelected} />
      {phase === 'execution' ? (
        <>
          <Board projectId={projectId} deliveryId={d.id} onOpenCard={onOpenCard} />
          <h3 style={{ margin: 0 }}>Histórico de cards</h3>
          <DeliveryHistory deliveryId={d.id} onOpenCard={onOpenCard} />
        </>
      ) : stage ? (
        <StageEditor key={stage.id} delivery={d} stage={stage} editable={phase === d.phase} />
      ) : (
        <Muted>A fase {PHASE_LABELS[phase]} ainda não começou.</Muted>
      )}
    </Panel>
  );
}

function formatDate(iso: string | null): string {
  return iso ? new Date(iso).toLocaleString('pt-BR', { dateStyle: 'short', timeStyle: 'short' }) : '';
}

/** Read-only view of an archived delivery. */
function ArchivedDelivery({ delivery }: { delivery: DeliverySummary }) {
  return (
    <Panel style={{ display: 'flex', flexDirection: 'column', gap: 12 }}>
      <Row $justify="space-between" style={{ alignItems: 'flex-start' }}>
        <div>
          <h2 style={{ margin: 0 }}>{delivery.title}</h2>
          {delivery.objective && <Muted>{delivery.objective}</Muted>}
        </div>
        <DeliveryActions delivery={delivery} />
      </Row>
      <Muted>
        Arquivada em {formatDate(delivery.archived_at)} por {delivery.archived_by} · fase {PHASE_LABELS[delivery.phase]}
      </Muted>
      <p style={{ margin: 0 }}>{delivery.archive_reason}</p>
    </Panel>
  );
}

type ListTab = 'active' | 'archive';

export function DeliveriesView({ projectId, onOpenCard }: { projectId: string; onOpenCard: (card: TaskCard) => void }) {
  const deliveries = useQuery({ queryKey: queryKeys.deliveries(projectId), queryFn: () => api.listDeliveries(projectId) });
  const archived = useQuery({
    queryKey: queryKeys.archivedDeliveries(projectId),
    queryFn: () => api.listArchivedDeliveries(projectId),
  });
  const [tab, setTab] = useState<ListTab>('active');
  const [selected, setSelected] = useState<string | null>(null);
  const list = (tab === 'active' ? deliveries.data : archived.data) ?? [];
  // Falls back to the first item when the selection left the list (archived, unarchived or deleted).
  const current = list.find((d) => d.id === selected) ?? list[0] ?? null;

  return (
    <Layout>
      <Panel>
        <Tabs role="tablist">
          <Tab role="tab" aria-selected={tab === 'active'} $active={tab === 'active'} onClick={() => setTab('active')}>
            Ativas
          </Tab>
          <Tab role="tab" aria-selected={tab === 'archive'} $active={tab === 'archive'} onClick={() => setTab('archive')}>
            Arquivo
          </Tab>
        </Tabs>
        <List aria-label={tab === 'active' ? 'Entregas ativas' : 'Entregas arquivadas'}>
          {list.map((d) => (
            <li key={d.id}>
              <Item $active={d.id === current?.id} onClick={() => setSelected(d.id)}>
                <span>{d.title}</span>
                {tab === 'active' ? (
                  <Muted>{PHASE_LABELS[d.phase]}</Muted>
                ) : (
                  <>
                    <Muted>
                      {formatDate(d.archived_at)} · {d.archived_by}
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
        <ArchivedDelivery delivery={current} />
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
