import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { Plus } from 'lucide-react';
import { useState, type FormEvent } from 'react';
import { Link, useNavigate } from 'react-router';
import styled from 'styled-components';
import { defaultBoard, useBoards } from '../../hooks/useBoards';
import { queryKeys } from '../../hooks/useWebSocket';
import { epicPath, type EpicsTab } from '../../routes/paths';
import { api, errorMessage } from '../../services/api';
import { authorLabel } from '../../services/authorship';
import {
  Button,
  ErrorText,
  Input,
  Label,
  Muted,
  Panel,
  ProgressBar,
  Row,
  Select,
  Stack,
  Table,
  TableContainer,
  Td,
  Text,
  TextArea,
  Th,
} from '../ui';
import type { EpicSummary } from '../../types/api';
import { EpicRowActions } from './EpicRowActions';
import { EpicStatusBadge } from './EpicStatusBadge';

const ProgressRow = styled(Row)`
  white-space: nowrap;
`;

export function EpicProgressBar({ done, total }: { done: number; total: number }) {
  if (total === 0) return <Muted>Sem cards</Muted>;
  return (
    <ProgressRow $gap={1} $wrap={false}>
      <Stack $minWidth={64}>
        <ProgressBar value={done} max={total} label={`${done} de ${total} cards concluídos`} />
      </Stack>
      <Text $size="sm" aria-hidden>
        {done}/{total}
      </Text>
    </ProgressRow>
  );
}

function formatDate(iso: string | null): string {
  return iso ? new Date(iso).toLocaleString('pt-BR', { dateStyle: 'short', timeStyle: 'short' }) : '';
}

/** A new epic straight from a PRD, for work that did not go through Discover; its PRD is approved by its creator. */
function NewEpic({ projectId }: { projectId: string }) {
  const queryClient = useQueryClient();
  const navigate = useNavigate();
  const boards = useBoards(projectId);
  const [open, setOpen] = useState(false);
  const [title, setTitle] = useState('');
  const [objective, setObjective] = useState('');
  const [prd, setPrd] = useState('');
  const [chosenBoardId, setChosenBoardId] = useState<string | null>(null);
  const boardId = chosenBoardId ?? defaultBoard(boards.data)?.id ?? '';
  const create = useMutation({
    mutationFn: () => api.createEpic(projectId, { title, objective, prd, ...(boardId ? { board_id: boardId } : {}) }),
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
      <Row>
        <Button onClick={() => setOpen(true)}>
          <Plus size={14} /> Novo épico
        </Button>
      </Row>
    );
  }
  return (
    <Panel>
      <Stack as="form" $gap={2} $maxWidth={560} onSubmit={submit} aria-label="Novo épico">
        <Muted>Prefira o Discover para partir de uma ideia. Aqui, o PRD informado fica aprovado por você.</Muted>
        <Label>
          Título do épico
          <Input value={title} onChange={(e) => setTitle(e.target.value)} placeholder="Ex.: Autenticação via GitHub" />
        </Label>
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
        <Label>
          Objetivo
          <TextArea rows={2} value={objective} onChange={(e) => setObjective(e.target.value)} />
        </Label>
        <Label>
          PRD (Markdown)
          <TextArea rows={8} value={prd} onChange={(e) => setPrd(e.target.value)} />
        </Label>
        {create.error && <ErrorText role="alert">{errorMessage(create.error)}</ErrorText>}
        <Row>
          <Button $variant="primary" type="submit" disabled={!title.trim() || create.isPending}>
            <Plus size={14} /> Criar épico
          </Button>
          <Button type="button" onClick={() => setOpen(false)}>
            Cancelar
          </Button>
        </Row>
      </Stack>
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
    <Stack $gap={4}>
      {tab === 'active' && <NewEpic projectId={projectId} />}
      {query.error && <ErrorText role="alert">{errorMessage(query.error)}</ErrorText>}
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
          <TableContainer>
            <Table aria-label={tab === 'active' ? 'Épicos ativos' : 'Épicos arquivados'}>
              <thead>
                <tr>
                  <Th>Épico</Th>
                  <Th>Estado</Th>
                  <Th>Progresso</Th>
                  {tab === 'active' && <Th aria-label="Ações" />}
                  {tab === 'archive' && <Th>Arquivado</Th>}
                </tr>
              </thead>
              <tbody>
                {list.map((epic) => (
                  <tr key={epic.id}>
                    <Td>
                      <Link to={epicPath(projectId, epic.id)}>{epic.title}</Link>
                      {epic.objective && (
                        <div>
                          <Muted>{epic.objective}</Muted>
                        </div>
                      )}
                    </Td>
                    <Td>
                      <EpicStatusBadge status={epic.status} archived={epic.archived_at !== null} />
                    </Td>
                    <Td>
                      <EpicProgressBar done={epic.cards_done} total={epic.cards_total} />
                    </Td>
                    {tab === 'active' && (
                      <Td>
                        <EpicRowActions epic={epic} />
                      </Td>
                    )}
                    {tab === 'archive' && (
                      <Td>
                        <Muted>
                          {formatDate(epic.archived_at)} · {authorLabel(epic.archived_by, epic.archived_by_legacy)}
                        </Muted>
                        <div>
                          <Muted>{epic.archive_reason}</Muted>
                        </div>
                      </Td>
                    )}
                  </tr>
                ))}
              </tbody>
            </Table>
          </TableContainer>
        </Panel>
      )}
    </Stack>
  );
}
