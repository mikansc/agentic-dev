import { useInfiniteQuery } from '@tanstack/react-query';
import { ExternalLink, MessageSquare } from 'lucide-react';
import styled from 'styled-components';
import { queryKeys } from '../../hooks/useWebSocket';
import { api, errorMessage } from '../../services/api';
import { Button, ErrorText, Muted, Row } from '../../styles/ui';
import type { GitHubIssue } from '../../types/api';
import { Notice } from './DiscoverNotices';
import { formatIssueIdea } from './formatIssueIdea';
import type { IdeaSourceScreenProps } from './ideaSources';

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

/** The repository's open issues, newest first. Reads GitHub through the API: no runner needed. */
export function IssuesSourceScreen({ projectId, onImport }: IdeaSourceScreenProps) {
  const issues = useInfiniteQuery({
    queryKey: queryKeys.githubIssues(projectId),
    queryFn: ({ pageParam }) => api.listGitHubIssues(projectId, pageParam),
    initialPageParam: 1,
    getNextPageParam: (last) => last.next_page ?? undefined,
  });
  const pages = issues.data?.pages ?? [];
  const items = uniqueIssues(pages.flatMap((p) => p.items));

  return (
    <>
      <Muted>Os comentários das issues não são importados.</Muted>
      {pages.some((p) => p.truncated) && (
        <Notice role="status">O GitHub limita esta busca: nem todas as issues abertas aparecem na lista.</Notice>
      )}
      {issues.isLoading && <Muted>Carregando issues…</Muted>}
      {issues.isSuccess && items.length === 0 && (
        <Muted data-testid="issues-empty">Nenhuma issue aberta neste repositório.</Muted>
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
      {issues.error && <ErrorText role="alert">{errorMessage(issues.error)}</ErrorText>}
      {issues.hasNextPage && (
        <Button type="button" onClick={() => void issues.fetchNextPage()} disabled={issues.isFetchingNextPage}>
          Carregar mais
        </Button>
      )}
    </>
  );
}
