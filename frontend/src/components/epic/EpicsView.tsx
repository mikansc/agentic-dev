import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { Plus } from 'lucide-react';
import { useState, type FormEvent } from 'react';
import { Link, useNavigate } from 'react-router';
import styled from 'styled-components';
import { queryKeys } from '../../hooks/useWebSocket';
import { epicPath, type EpicsTab } from '../../routes/paths';
import { api, errorMessage } from '../../services/api';
import { authorLabel } from '../../services/authorship';
import { Button, ErrorText, Input, Label, Muted, Panel, TextArea } from '../../styles/ui';
import type { EpicSummary } from '../../types/api';
import { EpicStatusBadge } from './EpicStatusBadge';

const Table = styled.table`
  width: 100%;
  border-collapse: collapse;
  font-size: 14px;
  th, td { text-align: left; padding: 8px 10px; border-bottom: 1px solid ${({ theme }) => theme.colors.border}; }
  th { color: ${({ theme }) => theme.colors.textMuted}; font-weight: 500; font-size: 12px; }
  a { color: ${({ theme }) => theme.colors.text}; font-weight: 500; text-decoration: none; }
  a:hover { text-decoration: underline; }
`;

const Progress = styled.span`
  display: inline-flex;
  align-items: center;
  gap: 6px;
  white-space: nowrap;
`;

const Bar = styled.span<{ $value: number }>`
  width: 64px;
  height: 6px;
  border-radius: 3px;
  background: ${({ theme }) => theme.colors.border};
  position: relative;
  overflow: hidden;
  &::after {
    content: '';
    position: absolute;
    inset: 0 auto 0 0;
    width: ${({ $value }) => Math.round($value * 100)}%;
    background: ${({ theme }) => theme.colors.primary};
  }
`;

const Form = styled.form`
  display: flex;
  flex-direction: column;
  gap: 8px;
  max-width: 560px;
`;

export function EpicProgressBar({ done, total }: { done: number; total: number }) {
  if (total === 0) return <Muted>Sem cards</Muted>;
  return (
    <Progress aria-label={`${done} de ${total} cards concluídos`}>
      <Bar $value={done / total} aria-hidden />
      {done}/{total}
    </Progress>
  );
}

function formatDate(iso: string | null): string {
  return iso ? new Date(iso).toLocaleString('pt-BR', { dateStyle: 'short', timeStyle: 'short' }) : '';
}

/** A new epic straight from a PRD, for work that did not go through Discover; its PRD is approved by its creator. */
function NewEpic({ projectId }: { projectId: string }) {
  const queryClient = useQueryClient();
  const navigate = useNavigate();
  const [open, setOpen] = useState(false);
  const [title, setTitle] = useState('');
  const [objective, setObjective] = useState('');
  const [prd, setPrd] = useState('');
  const create = useMutation({
    mutationFn: () => api.createEpic(projectId, { title, objective, prd }),
    onSuccess: (epic) => {
      void queryClient.invalidateQueries({ queryKey: queryKeys.epics(projectId) });
      void navigate(epicPath(projectId, epic.id));
    },
  });
  const submit = (e: FormEvent) => {
    e.preventDefault();
    if (title.trim()) create.mutate();
  };
  if (!open) {
    return (
      <div>
        <Button onClick={() => setOpen(true)}>
          <Plus size={14} /> Novo épico
        </Button>
      </div>
    );
  }
  return (
    <Panel>
      <Form onSubmit={submit} aria-label="Novo épico">
        <Muted>Prefira o Discover para partir de uma ideia. Aqui, o PRD informado fica aprovado por você.</Muted>
        <Label>
          Título do épico
          <Input value={title} onChange={(e) => setTitle(e.target.value)} placeholder="Ex.: Autenticação via GitHub" />
        </Label>
        <Label>
          Objetivo
          <TextArea rows={2} value={objective} onChange={(e) => setObjective(e.target.value)} />
        </Label>
        <Label>
          PRD (Markdown)
          <TextArea rows={8} value={prd} onChange={(e) => setPrd(e.target.value)} />
        </Label>
        {create.error && <ErrorText>{errorMessage(create.error)}</ErrorText>}
        <div style={{ display: 'flex', gap: 8 }}>
          <Button $variant="primary" type="submit" disabled={!title.trim() || create.isPending}>
            <Plus size={14} /> Criar épico
          </Button>
          <Button type="button" onClick={() => setOpen(false)}>
            Cancelar
          </Button>
        </div>
      </Form>
    </Panel>
  );
}

interface Props {
  projectId: string;
  /** Which list is shown; the page keeps it in the URL. */
  tab: EpicsTab;
}

/** The project's epics (feature 029): the active ones with their state and progress, or the archived ones. */
export function EpicsView({ projectId, tab }: Props) {
  const active = useQuery({
    queryKey: queryKeys.epics(projectId),
    queryFn: () => api.listEpics(projectId),
    enabled: tab === 'active',
  });
  const archived = useQuery({
    queryKey: queryKeys.archivedEpics(projectId),
    queryFn: () => api.listArchivedEpics(projectId),
    enabled: tab === 'archive',
  });
  const query = tab === 'active' ? active : archived;
  const list: EpicSummary[] = query.data ?? [];

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 16 }}>
      {tab === 'active' && <NewEpic projectId={projectId} />}
      {query.error && <ErrorText>{errorMessage(query.error)}</ErrorText>}
      {query.isLoading ? (
        <Muted>Carregando épicos…</Muted>
      ) : list.length === 0 ? (
        <Panel>
          <Muted>
            {tab === 'active'
              ? 'Nenhum épico ainda. Confirme uma ideia no Discover para criar o primeiro.'
              : 'Épicos arquivados aparecem aqui.'}
          </Muted>
        </Panel>
      ) : (
        <Panel>
          <Table aria-label={tab === 'active' ? 'Épicos ativos' : 'Épicos arquivados'}>
            <thead>
              <tr>
                <th>Épico</th>
                <th>Estado</th>
                <th>Progresso</th>
                {tab === 'archive' && <th>Arquivado</th>}
              </tr>
            </thead>
            <tbody>
              {list.map((epic) => (
                <tr key={epic.id}>
                  <td>
                    <Link to={epicPath(projectId, epic.id)}>{epic.title}</Link>
                    {epic.objective && (
                      <div>
                        <Muted>{epic.objective}</Muted>
                      </div>
                    )}
                  </td>
                  <td>
                    <EpicStatusBadge status={epic.status} archived={epic.archived_at !== null} />
                  </td>
                  <td>
                    <EpicProgressBar done={epic.cards_done} total={epic.cards_total} />
                  </td>
                  {tab === 'archive' && (
                    <td>
                      <Muted>
                        {formatDate(epic.archived_at)} · {authorLabel(epic.archived_by, epic.archived_by_legacy)}
                      </Muted>
                      <div>
                        <Muted>{epic.archive_reason}</Muted>
                      </div>
                    </td>
                  )}
                </tr>
              ))}
            </tbody>
          </Table>
        </Panel>
      )}
    </div>
  );
}
