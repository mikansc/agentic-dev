import { useQuery, useQueryClient } from '@tanstack/react-query';
import { Plus } from 'lucide-react';
import { useEffect, useMemo, useState } from 'react';
import { useLocation, useNavigate } from 'react-router';
import styled from 'styled-components';
import { queryKeys } from '../../hooks/useWebSocket';
import { parseProjectPath, switchProjectPath } from '../../routes/paths';
import { api, errorMessage } from '../../services/api';
import { Button, ErrorText, Input, Muted, Row } from '../../styles/ui';
import { Modal } from '../layout/Modal';

/** Case- and accent-insensitive form used by the name search. */
export const normalize = (s: string) => s.normalize('NFD').replace(/\p{Diacritic}/gu, '').toLowerCase();

const Table = styled.table`
  width: 100%;
  border-collapse: collapse;
  table-layout: fixed;
  th, td {
    padding: 8px 10px;
    text-align: left;
    border-bottom: 1px solid ${({ theme }) => theme.colors.border};
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }
  th { font-size: 12px; font-weight: 600; color: ${({ theme }) => theme.colors.textMuted}; }
  th:nth-child(3), td:nth-child(3) { width: 110px; }
  tbody tr { cursor: pointer; }
  tbody tr:hover { background: ${({ theme }) => theme.colors.surfaceRaised}; }
  @media (max-width: 760px) { th:nth-child(2), td:nth-child(2) { display: none; } }
`;

const NameButton = styled.button`
  max-width: 100%;
  padding: 0;
  border: none;
  background: none;
  cursor: pointer;
  font-weight: 600;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  vertical-align: middle;
`;

const Badge = styled.span`
  margin-left: 8px;
  padding: 1px 6px;
  border-radius: 999px;
  font-size: 11px;
  background: ${({ theme }) => theme.colors.primaryMuted};
  color: ${({ theme }) => theme.colors.primary};
`;

const Status = styled.span<{ $on: boolean }>`
  display: inline-flex;
  align-items: center;
  gap: 6px;
  font-size: 12px;
  color: ${({ $on, theme }) => ($on ? theme.colors.success : theme.colors.textMuted)};
  &::before {
    content: '';
    width: 8px;
    height: 8px;
    border-radius: 50%;
    background: ${({ $on, theme }) => ($on ? theme.colors.success : theme.colors.border)};
  }
`;

interface Props {
  onClose: () => void;
  onCreateProject: () => void;
}

export function AllProjectsModal({ onClose, onCreateProject }: Props) {
  const queryClient = useQueryClient();
  const projects = useQuery({ queryKey: queryKeys.projects, queryFn: api.listProjects });
  const { pathname } = useLocation();
  const navigate = useNavigate();
  const [query, setQuery] = useState('');
  const currentId = parseProjectPath(pathname)?.projectId;

  // The WebSocket only follows the current project: refresh the others' runner status.
  useEffect(() => {
    void queryClient.invalidateQueries({ queryKey: queryKeys.projects });
  }, [queryClient]);

  const filtered = useMemo(() => {
    const needle = normalize(query.trim());
    return (projects.data ?? []).filter((p) => normalize(p.name).includes(needle));
  }, [projects.data, query]);

  const open = (projectId: string) => {
    onClose();
    void navigate(switchProjectPath(pathname, projectId));
  };

  return (
    <Modal title="Todos os projetos" onClose={onClose}>
      <Row style={{ flexWrap: 'nowrap' }}>
        <Input
          type="search"
          aria-label="Buscar projeto por nome"
          placeholder="Buscar por nome…"
          value={query}
          onChange={(e) => setQuery(e.target.value)}
          autoFocus
        />
        <Button type="button" onClick={onCreateProject} style={{ flexShrink: 0 }}>
          <Plus size={14} /> Novo projeto
        </Button>
      </Row>
      {projects.error && <ErrorText>{errorMessage(projects.error)}</ErrorText>}
      {projects.isPending ? (
        <Muted>Carregando…</Muted>
      ) : (
        <Table>
          <thead>
            <tr>
              <th scope="col">Nome</th>
              <th scope="col">Repositório</th>
              <th scope="col">Runner</th>
            </tr>
          </thead>
          <tbody>
            {filtered.map((p) => (
              <tr key={p.id} aria-current={p.id === currentId ? 'true' : undefined} onClick={() => open(p.id)}>
                <td>
                  <NameButton type="button" title={p.name}>
                    {p.name}
                  </NameButton>
                  {p.id === currentId && <Badge>Atual</Badge>}
                </td>
                <td title={p.repo_url}>
                  <Muted>{p.repo_url}</Muted>
                </td>
                <td>
                  <Status $on={p.runner_online}>{p.runner_online ? 'online' : 'offline'}</Status>
                </td>
              </tr>
            ))}
            {filtered.length === 0 && (
              <tr>
                <td colSpan={3}>
                  <Muted>Nenhum projeto corresponde à busca.</Muted>
                </td>
              </tr>
            )}
          </tbody>
        </Table>
      )}
    </Modal>
  );
}
