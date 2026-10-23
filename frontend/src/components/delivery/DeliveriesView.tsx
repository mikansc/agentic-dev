import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { Plus } from 'lucide-react';
import { useEffect, useState, type FormEvent } from 'react';
import styled from 'styled-components';
import { queryKeys } from '../../hooks/useWebSocket';
import { api, errorMessage } from '../../services/api';
import { Button, ErrorText, Input, Label, Muted, Panel, TextArea } from '../../styles/ui';
import { PHASE_LABELS, type DeliveryPhase, type TaskCard } from '../../types/api';
import { Board } from '../kanban/Board';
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
      <div>
        <h2 style={{ margin: 0 }}>{d.title}</h2>
        {d.objective && <Muted>{d.objective}</Muted>}
      </div>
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

export function DeliveriesView({ projectId, onOpenCard }: { projectId: string; onOpenCard: (card: TaskCard) => void }) {
  const deliveries = useQuery({ queryKey: queryKeys.deliveries(projectId), queryFn: () => api.listDeliveries(projectId) });
  const [selected, setSelected] = useState<string | null>(null);
  const selectedId = selected ?? deliveries.data?.[0]?.id ?? null;

  return (
    <Layout>
      <Panel>
        <List>
          {deliveries.data?.map((d) => (
            <li key={d.id}>
              <Item $active={d.id === selectedId} onClick={() => setSelected(d.id)}>
                <span>{d.title}</span>
                <Muted>{PHASE_LABELS[d.phase]}</Muted>
              </Item>
            </li>
          ))}
          {deliveries.data?.length === 0 && <Muted>Nenhuma entrega ainda.</Muted>}
        </List>
        <NewDelivery projectId={projectId} onCreated={setSelected} />
      </Panel>
      {selectedId ? (
        <DeliveryDetail projectId={projectId} deliveryId={selectedId} onOpenCard={onOpenCard} />
      ) : (
        <Panel>
          <Muted>Crie uma entrega para iniciar o fluxo Discovery → Execução.</Muted>
        </Panel>
      )}
    </Layout>
  );
}
