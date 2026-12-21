import { ExternalLink, GitBranch, MessagesSquare } from 'lucide-react';
import { useContext } from 'react';
import { useEpicUsage } from '../../hooks/useEpicUsage';
import { ideaPath } from '../../routes/paths';
import { primaryRepoUrl } from '../../services/projectRepositories';
import { repoWebUrl } from '../../services/repoUrl';
import { IconLink, InlineCode, Muted, PageHeader, Row, Stack, Text } from '../ui';
import type { Epic, EpicUsage, FeaturePrState } from '../../types/api';
import { formatTokens, formatUsd } from '../../utils/formatUsage';
import { ProjectContext } from '../layout/ProjectContext';
import { EpicActions } from './EpicActions';
import { EpicStatusBadge } from './EpicStatusBadge';
import { PRODUCT_REVIEW_TEXT } from './ProductReviewNotice';

/** A feature PR's state as the user follows it: draft while cards run, ready once they are all done (US5). */
export function featurePrLabel(epic: Epic, state: FeaturePrState | null | undefined): string {
  if (state === 'merged') return 'PR mergeado';
  if (state === 'closed') return 'PR fechado sem merge';
  if (epic.status === 'completed') return 'PR pronto para merge';
  return 'PR em rascunho';
}

/** Total tokens and estimated US$ of the epic; "estimativa parcial" when some records have no cost. */
function EpicUsageLine({ usage }: { usage: EpicUsage }) {
  return (
    <Muted aria-label="Consumo do épico">
      Consumo: {formatTokens(usage.tokens.total)} tokens · {formatUsd(usage.cost_usd)} estimados
      {usage.no_data_runs > 0 && (
        <Text $tone="warning" role="status">
          {' '}
          · estimativa parcial
        </Text>
      )}
    </Muted>
  );
}

/** Title, objective, state (and "Produto em revisão"), links (source idea, the feature branch and PR of each
 * prepared repository, epic 1e9a218d, D13) and the archive/delete actions. */
export function EpicHeader({ epic, onDeleted }: { epic: Epic; onDeleted?: () => void }) {
  // Without per-repository rows, the branch links to the project's repository, when known.
  const project = useContext(ProjectContext)?.project;
  const repoUrl = project ? primaryRepoUrl(project) : undefined;
  const branch = epic.feature_branch;
  const prs = epic.feature_prs ?? [];
  // While planning, `repositories` is only the approval's preview: a repository with a feature PR has the
  // branch even when it left the affected set, so its link stays.
  const branches = branch
    ? [
        ...epic.repositories.filter((repo) => repo.has_branch),
        ...prs.filter((pr) => !epic.repositories.some((repo) => repo.has_branch && repo.repository_id === pr.repository_id)),
      ]
    : [];
  const labelled = prs.length > 1;
  // An archived epic shows only its report, so it does not ask for the consumption.
  const usage = useEpicUsage(epic.project_id, epic.id, epic.archived_at === null).data;
  return (
    <Stack $gap={2}>
      <PageHeader
        title={epic.title}
        description={epic.objective || undefined}
        actions={
          <>
            <EpicStatusBadge status={epic.status} archived={epic.archived_at !== null} />
            {epic.product_in_review && !epic.archived_at && (
              <Text
                $tone="warning"
                role="status"
                title={PRODUCT_REVIEW_TEXT}
                data-testid="product-review-badge"
              >
                Produto em revisão
              </Text>
            )}
            <EpicActions epic={epic} onDeleted={onDeleted} />
          </>
        }
      />
      {usage && <EpicUsageLine usage={usage} />}
      <Row $gap={2}>
        {epic.source_idea_id && (
          <IconLink to={ideaPath(epic.project_id, epic.source_idea_id)}>
            <MessagesSquare size={13} aria-hidden /> Ver conversa de origem
          </IconLink>
        )}
        {branch &&
          branches.length > 0 &&
          branches.map((repo) => (
            <IconLink key={repo.repository_id} href={`${repoWebUrl(repo.repo_url)}/tree/${branch}`} external>
              <GitBranch size={13} aria-hidden /> {branches.length > 1 && `${repo.label}: `}
              <InlineCode>{branch}</InlineCode>
            </IconLink>
          ))}
        {branch &&
          branches.length === 0 &&
          (repoUrl ? (
            <IconLink href={`${repoWebUrl(repoUrl)}/tree/${branch}`} external>
              <GitBranch size={13} aria-hidden /> <InlineCode>{branch}</InlineCode>
            </IconLink>
          ) : (
            <Muted>
              <GitBranch size={13} aria-hidden /> <InlineCode>{branch}</InlineCode>
            </Muted>
          ))}
        {prs.map(
          (pr) =>
            pr.url && (
              <IconLink key={pr.repository_id} href={pr.url} external>
                <ExternalLink size={13} aria-hidden /> {labelled && `${pr.label}: `}
                {pr.state === 'closed' ? (
                  <Text $tone="warning">{featurePrLabel(epic, pr.state)}</Text>
                ) : (
                  featurePrLabel(epic, pr.state)
                )}
              </IconLink>
            ),
        )}
        {epic.status === 'completed' && epic.completed_at && (
          <Muted>Concluído em {new Date(epic.completed_at).toLocaleString('pt-BR')}</Muted>
        )}
      </Row>
    </Stack>
  );
}
