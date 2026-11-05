import { useInfiniteQuery, useQuery } from '@tanstack/react-query';
import { ExternalLink, MessageSquare } from 'lucide-react';
import { useState } from 'react';
import styled from 'styled-components';
import { useDebouncedValue } from '../../hooks/useDebouncedValue';
import { queryKeys } from '../../hooks/useWebSocket';
import { api, isGitHubAuthorizationRequired } from '../../services/api';
import { Button, ErrorText, Input, Label, Muted, Row } from '../../styles/ui';
import type { GitHubIssue, GitHubIssueOrder } from '../../types/api';
import { GitHubReauthorize } from '../common/GitHubReauthorize';
import { Notice } from './DiscoverNotices';
import { formatIssueIdea } from './formatIssueIdea';
import type { IdeaSourceScreenProps } from './ideaSources';
import { issuesErrorMessage } from './issuesErrorMessage';

const SEARCH_DEBOUNCE_MS = 400;
const ISSUES_STALE_MS = 60_000;
const LABELS_STALE_MS = 5 * 60_000;
// Same limits as the API (github_issues.py).
const MAX_TERM_LENGTH = 128;
const MAX_FILTER_LABELS = 10;

const Filters = styled.div`
  display: grid;
  grid-template-columns: 1fr auto;
  gap: ${({ theme }) => theme.space(2)};
`;

const Select = styled.select`
  padding: 8px 10px;
  border-radius: ${({ theme }) => theme.radii.sm};
  border: 1px solid ${({ theme }) => theme.colors.border};
  background: ${({ theme }) => theme.colors.bg};
  color: ${({ theme }) => theme.colors.text};
`;

const LabelOptions = styled.fieldset`
  display: flex;
  flex-wrap: wrap;
  gap: 4px ${({ theme }) => theme.space(3)};
  max-height: 96px;
  overflow-y: auto;
  border: none;
  margin: 0;
  padding: 0;
  font-size: 13px;
  legend { font-size: 12px; color: ${({ theme }) => theme.colors.textMuted}; padding: 0; margin-bottom: 4px; }
`;

const LabelOption = styled.label`
  display: inline-flex;
  align-items: center;
  gap: 4px;
  overflow-wrap: anywhere;
`;

const List = styled.ul`
  list-style: none;
  margin: 0;
  padding: 0;
  display: flex;
  flex-direction: column;
  gap: ${({ theme }) => theme.space(2)};
`;

const Item = styled.li`
  display: flex;
  flex-direction: column;
  gap: 6px;
  padding: 10px 12px;
  border: 1px solid ${({ theme }) => theme.colors.border};
  border-radius: ${({ theme }) => theme.radii.sm};
`;

const Title = styled.span`
  font-weight: 600;
  overflow-wrap: anywhere;
`;

const LabelBadge = styled.span`
  padding: 1px 6px;
  border-radius: 999px;
  font-size: 11px;
  background: ${({ theme }) => theme.colors.primaryMuted};
  color: ${({ theme }) => theme.colors.primary};
`;

const Meta = styled(Muted)`
  display: inline-flex;
  align-items: center;
  gap: 4px;
`;

const IssueLink = styled.a`
  display: inline-flex;
  align-items: center;
  gap: 4px;
  font-size: 12px;
  color: ${({ theme }) => theme.colors.primary};
`;

/** A new issue shifts the pages already loaded, so the same issue can come back in the next one. */
function uniqueIssues(issues: GitHubIssue[]): GitHubIssue[] {
  return [...new Map(issues.map((issue) => [issue.number, issue])).values()];
}

/** The repository's open issues, newest first unless changed. Reads GitHub through the API: no runner needed. */
export function IssuesSourceScreen({ projectId, onImport }: IdeaSourceScreenProps) {
  // One debounce for both, so typing and then ticking a label is a single search.
  const [search, setSearch] = useState({ term: '', labels: [] as string[] });
  const [order, setOrder] = useState<GitHubIssueOrder>('desc');
  const applied = useDebouncedValue(search, SEARCH_DEBOUNCE_MS);
  const filters = { q: applied.term.trim(), labels: applied.labels, order };
  const atLabelLimit = search.labels.length >= MAX_FILTER_LABELS;

  const labels = useQuery({
    queryKey: queryKeys.githubLabels(projectId),
    queryFn: ({ signal }) => api.listGitHubLabels(projectId, signal),
    staleTime: LABELS_STALE_MS,
    retry: false,
  });
  // Labels are the probe for Issues: Read (D4), so nothing about the issues shows before they answer.
  // A query turned off still returns what it has in cache: the render has to check this too.
  const ready = labels.isSuccess;

  // Each combination of filters is its own list, so a change always starts from the first page.
  const issues = useInfiniteQuery({
    queryKey: queryKeys.githubIssues(projectId, filters),
    queryFn: ({ pageParam, signal }) => api.listGitHubIssues(projectId, pageParam, filters, signal),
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
      <Filters>
        <Label>
          Buscar por palavras do título
          <Input
            type="search"
            maxLength={MAX_TERM_LENGTH}
            value={search.term}
            onChange={(event) => setSearch({ ...search, term: event.target.value })}
          />
        </Label>
        <Label>
          Ordenar
          <Select value={order} onChange={(event) => setOrder(event.target.value as GitHubIssueOrder)}>
            <option value="desc">Mais recentes primeiro</option>
            <option value="asc">Mais antigas primeiro</option>
          </Select>
        </Label>
      </Filters>
      {labels.data && labels.data.items.length > 0 && (
        <LabelOptions>
          <legend>Labels</legend>
          {labels.data.items.map((name) => {
            const checked = search.labels.includes(name);
            return (
              <LabelOption key={name}>
                <input
                  type="checkbox"
                  checked={checked}
                  disabled={atLabelLimit && !checked}
                  onChange={() => toggleLabel(name)}
                />
                {name}
              </LabelOption>
            );
          })}
        </LabelOptions>
      )}
      {atLabelLimit && <Muted>Selecione até {MAX_FILTER_LABELS} labels por busca.</Muted>}
      {labels.data?.truncated && <Muted>Este repositório tem mais labels do que os listados aqui.</Muted>}
      {pages.some((p) => p.truncated) && (
        <Notice role="status">O GitHub limita esta busca: nem todas as issues abertas aparecem na lista.</Notice>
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
        <List aria-label="Issues abertas">
          {items.map((issue) => (
            <Item key={issue.number}>
              <Title>{issue.title}</Title>
              {issue.labels.length > 0 && (
                <Row $gap={1}>
                  {issue.labels.map((label) => (
                    <LabelBadge key={label}>{label}</LabelBadge>
                  ))}
                </Row>
              )}
              <Row $gap={3}>
                <Meta>Aberta em {new Date(issue.created_at).toLocaleDateString('pt-BR')}</Meta>
                <Meta aria-label={`Comentários: ${issue.comments}`}>
                  <MessageSquare size={12} aria-hidden /> {issue.comments}
                </Meta>
                <IssueLink href={issue.html_url} target="_blank" rel="noopener noreferrer">
                  #{issue.number} no GitHub <ExternalLink size={12} aria-hidden />
                </IssueLink>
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
            </Item>
          ))}
        </List>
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
