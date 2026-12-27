import { useInfiniteQuery, useQuery } from '@tanstack/react-query';
import { ExternalLink, MessageSquare } from 'lucide-react';
import { useState } from 'react';
import styled from 'styled-components';
import { useDebouncedValue } from '../../hooks/useDebouncedValue';
import { queryKeys } from '../../hooks/useWebSocket';
import { api, isGitHubAuthorizationRequired } from '../../services/api';
import {
  Badge,
  Button,
  ErrorText,
  IconLink,
  InsetCard,
  Label,
  Muted,
  Notice,
  PlainList,
  Row,
  SearchInput,
  Select,
  Text,
} from '../ui';
import type { GitHubIssue, GitHubIssueOrder } from '../../types/api';
import { GitHubReauthorize } from '../auth/GitHubReauthorize';
import { formatIssueIdea } from './formatIssueIdea';
import type { IdeaSourceScreenProps } from './ideaSources';
import { issuesErrorMessage } from './issuesErrorMessage';
import { LabelsDropdown } from './LabelsDropdown';

export const SEARCH_DEBOUNCE_MS = 400;
const ISSUES_STALE_MS = 60_000;

const SearchLabel = styled(Label)`
  flex: 1;
  min-width: 0;
`;
const LABELS_STALE_MS = 5 * 60_000;
// Same limits as the API (github_issues.py).
const MAX_TERM_LENGTH = 128;
const MAX_FILTER_LABELS = 10;

/** A new issue shifts the pages already loaded, so the same issue can come back in the next one. */
function uniqueIssues(issues: GitHubIssue[]): GitHubIssue[] {
  return [...new Map(issues.map((issue) => [issue.number, issue])).values()];
}

/** The repository's open issues, newest first unless changed. Reads GitHub through the API: no runner needed. */
export function IssuesSourceScreen({ projectId, onImport }: IdeaSourceScreenProps) {
  const project = useQuery({
    queryKey: queryKeys.project(projectId),
    queryFn: () => api.getProject(projectId),
  });
  const activeRepositories = (project.data?.repositories ?? []).filter((repo) => repo.unlinked_at === null);
  const [pickedRepositoryId, setPickedRepositoryId] = useState('');
  const selectedRepositoryId =
    activeRepositories.length === 1
      ? (activeRepositories[0]?.id ?? '')
      : activeRepositories.some((repo) => repo.id === pickedRepositoryId)
        ? pickedRepositoryId
        : '';

  if (project.isPending) return <Muted>Carregando repositórios…</Muted>;
  if (project.error) return <ErrorText role="alert">{issuesErrorMessage(project.error)}</ErrorText>;

  return (
    <>
      <Label>
        Repositório
        <Select
          value={selectedRepositoryId}
          onChange={(event) => setPickedRepositoryId(event.target.value)}
        >
          {activeRepositories.length > 1 && <option value="">Selecione um repositório…</option>}
          {activeRepositories.map((repo) => (
            <option key={repo.id} value={repo.id}>
              {repo.label}
            </option>
          ))}
        </Select>
      </Label>
      {selectedRepositoryId ? (
        <IssuesRepositoryContent
          key={selectedRepositoryId}
          projectId={projectId}
          repositoryId={selectedRepositoryId}
          onImport={onImport}
        />
      ) : (
        <Muted>Selecione um repositório para carregar as labels e issues.</Muted>
      )}
    </>
  );
}

function IssuesRepositoryContent({
  projectId,
  repositoryId,
  onImport,
}: IdeaSourceScreenProps & { repositoryId: string }) {
  // One debounce for both, so typing and then ticking a label is a single search.
  const [search, setSearch] = useState({ term: '', labels: [] as string[] });
  const [order, setOrder] = useState<GitHubIssueOrder>('desc');
  const applied = useDebouncedValue(search, SEARCH_DEBOUNCE_MS);
  const filters = { q: applied.term.trim(), labels: applied.labels, order };
  const atLabelLimit = search.labels.length >= MAX_FILTER_LABELS;

  const labels = useQuery({
    queryKey: queryKeys.githubLabels(projectId, repositoryId),
    queryFn: ({ signal }) => api.listGitHubLabels(projectId, repositoryId, signal),
    staleTime: LABELS_STALE_MS,
    retry: false,
  });
  // Labels are the probe for Issues: Read (D4), so nothing about the issues shows before they answer.
  // A query turned off still returns what it has in cache: the render has to check this too.
  const ready = labels.isSuccess;

  // Each combination of filters is its own list, so a change always starts from the first page.
  const issues = useInfiniteQuery({
    queryKey: queryKeys.githubIssues(projectId, repositoryId, filters),
    queryFn: ({ pageParam, signal }) => api.listGitHubIssues(projectId, pageParam, filters, repositoryId, signal),
    initialPageParam: 1,
    getNextPageParam: (last) => last.next_page ?? undefined,
    staleTime: ISSUES_STALE_MS,
    retry: false,
    enabled: ready,
  });
  const pages = ready ? (issues.data?.pages ?? []) : [];
  const items = uniqueIssues(pages.flatMap((p) => p.items));
  const failure = labels.error ?? issues.error;

  // Repeats what failed: a page that did not load must not reload the ones already on the screen.
  const retry = () => {
    if (labels.error) void labels.refetch();
    else if (issues.isFetchNextPageError) void issues.fetchNextPage();
    else void issues.refetch();
  };

  // Sorted, so the same labels ticked in another order are the same list.
  const toggleLabel = (name: string) =>
    setSearch({
      ...search,
      labels: search.labels.includes(name)
        ? search.labels.filter((label) => label !== name)
        : [...search.labels, name].sort(),
    });

  return (
    <>
      <Muted>Os comentários das issues não são importados.</Muted>
      <Row $gap={2} $align="flex-end">
        <SearchLabel>
          Buscar por palavras do título
          <SearchInput
            maxLength={MAX_TERM_LENGTH}
            value={search.term}
            onValueChange={(term) => setSearch({ ...search, term })}
          />
        </SearchLabel>
        <Label>
          Ordenar
          <Select value={order} onChange={(event) => setOrder(event.target.value as GitHubIssueOrder)}>
            <option value="desc">Mais recentes primeiro</option>
            <option value="asc">Mais antigas primeiro</option>
          </Select>
        </Label>
      </Row>
      {labels.data && labels.data.items.length > 0 && (
        <LabelsDropdown
          options={labels.data.items}
          selected={search.labels}
          onToggle={toggleLabel}
          max={MAX_FILTER_LABELS}
        />
      )}
      {atLabelLimit && <Muted>Selecione até {MAX_FILTER_LABELS} labels por busca.</Muted>}
      {labels.data?.truncated && <Muted>Este repositório tem mais labels do que os listados aqui.</Muted>}
      {pages.some((p) => p.truncated) && (
        <Notice $tone="warning" role="status">
          O GitHub limita esta busca: nem todas as issues abertas aparecem na lista.
        </Notice>
      )}
      {(labels.isPending || issues.isLoading) && <Muted>Carregando issues…</Muted>}
      {ready && issues.isSuccess && items.length === 0 && (
        <Muted data-testid="issues-empty">
          {filters.q || filters.labels.length > 0
            ? 'Nenhuma issue encontrada com esses filtros.'
            : 'Nenhuma issue aberta neste repositório.'}
        </Muted>
      )}
      {items.length > 0 && (
        <PlainList aria-label="Issues abertas" $gap={2}>
          {items.map((issue) => (
            <InsetCard
              as="li"
              key={issue.number}
              $gap={1}
              $padding={3}
              $radius="sm"
              $surface="surface"
            >
              <Text $weight={600} $overflowWrap="anywhere">
                {issue.title}
              </Text>
              {issue.labels.length > 0 && (
                <Row $gap={1}>
                  {issue.labels.map((label) => (
                    <Badge key={label}>{label}</Badge>
                  ))}
                </Row>
              )}
              <Row $gap={3}>
                <Muted>Aberta em {new Date(issue.created_at).toLocaleDateString('pt-BR')}</Muted>
                <Row $gap={1} role="group" aria-label={`Comentários: ${issue.comments}`}>
                  <MessageSquare size={12} aria-hidden /> <Muted>{issue.comments}</Muted>
                </Row>
                <IconLink href={issue.html_url} $size="sm">
                  #{issue.number} no GitHub <ExternalLink size={12} aria-hidden />
                </IconLink>
              </Row>
              <Row $justify="flex-end">
                <Button
                  type="button"
                  aria-label={`Importar issue #${issue.number}`}
                  onClick={() => onImport(formatIssueIdea(issue))}
                >
                  Importar
                </Button>
              </Row>
            </InsetCard>
          ))}
        </PlainList>
      )}
      {failure &&
        (isGitHubAuthorizationRequired(failure) ? (
          <GitHubReauthorize message="Para listar as issues, reautorize o GitHub." />
        ) : (
          <Row>
            <ErrorText role="alert">{issuesErrorMessage(failure)}</ErrorText>
            <Button type="button" onClick={retry} disabled={labels.isFetching || issues.isFetching}>
              Tentar de novo
            </Button>
          </Row>
        ))}
      {ready && issues.hasNextPage && (
        <Button type="button" onClick={() => void issues.fetchNextPage()} disabled={issues.isFetchingNextPage}>
          Carregar mais
        </Button>
      )}
    </>
  );
}
