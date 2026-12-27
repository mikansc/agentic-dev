import { useQuery, useQueryClient } from '@tanstack/react-query';
import { Plus } from 'lucide-react';
import { useEffect, useMemo, useState } from 'react';
import styled from 'styled-components';
import { useOpenProject } from '../../hooks/useOpenProject';
import { useSelectedProject } from '../../hooks/useSelectedProject';
import { queryKeys } from '../../hooks/useWebSocket';
import { api, errorMessage } from '../../services/api';
import { repositorySummaryLabel } from '../../services/projectRepositories';
import { down } from '../../styles/theme';
import { normalize } from '../../utils/text';
import {
  Badge,
  Button,
  ErrorText,
  LoadingState,
  Row,
  SearchInput,
  Table,
  TableContainer,
  Td,
  Text,
  Th,
} from '../ui';
import { Modal } from '../ui';

/** Truncation and row affordance on top of the table primitives (RF: long names stay on one line). */
const ProjectTable = styled(Table)`
  table-layout: fixed;
  tbody tr { cursor: pointer; }
  tbody tr:hover { background: ${({ theme }) => theme.colors.surfaceRaised}; }
  ${down('md')} {
    th:nth-child(2), td:nth-child(2) { display: none; }
  }
`;

const CreateProjectButton = styled(Button)`
  flex-shrink: 0;
`;

interface Props {
  onClose: () => void;
  onCreateProject: () => void;
}

export function AllProjectsModal({ onClose, onCreateProject }: Props) {
  const queryClient = useQueryClient();
  const projects = useQuery({ queryKey: queryKeys.projects, queryFn: api.listProjects });
  const openProject = useOpenProject();
  const [query, setQuery] = useState('');
  const currentId = useSelectedProject().projectId;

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
    openProject(projectId);
  };

  return (
    <Modal title="Todos os projetos" onClose={onClose}>
      <Row $wrap={false}>
        <SearchInput
          aria-label="Buscar projeto por nome"
          placeholder="Buscar por nome…"
          value={query}
          onValueChange={setQuery}
          autoFocus
        />
        <CreateProjectButton type="button" onClick={onCreateProject}>
          <Plus size={14} /> Novo projeto
        </CreateProjectButton>
      </Row>
      {projects.error && <ErrorText role="alert">{errorMessage(projects.error)}</ErrorText>}
      {projects.isPending ? (
        <LoadingState />
      ) : (
        <TableContainer>
          <ProjectTable>
            <thead>
              <tr>
                <Th scope="col">Nome</Th>
                <Th scope="col">Repositórios</Th>
              </tr>
            </thead>
            <tbody>
              {filtered.map((project) => {
                const repoUrl = repositorySummaryLabel(project) ?? '';
                const repoTitle =
                  project.repositories.length > 1
                    ? project.repositories.map((r) => r.label).join(', ')
                    : repoUrl;
                return (
                <tr
                  key={project.id}
                  aria-current={project.id === currentId ? 'true' : undefined}
                  onClick={() => open(project.id)}
                >
                  <Td>
                    <Button
                      type="button"
                      $variant="ghost"
                      $size="sm"
                      title={project.name}
                      onClick={(event) => {
                        event.stopPropagation();
                        open(project.id);
                      }}
                    >
                      {project.name}
                    </Button>
                    {project.id === currentId && (
                      <Badge $tone="primary" $size="sm">
                        Atual
                      </Badge>
                    )}
                  </Td>
                  <Td title={repoTitle}>
                    <Text as="div" $mono $tone="muted" $truncate>
                      {repoUrl}
                    </Text>
                  </Td>
                </tr>
                );
              })}
              {filtered.length === 0 && (
                <tr>
                  <Td colSpan={2}>
                    <Text $tone="muted">Nenhum projeto corresponde à busca.</Text>
                  </Td>
                </tr>
              )}
            </tbody>
          </ProjectTable>
        </TableContainer>
      )}
    </Modal>
  );
}
