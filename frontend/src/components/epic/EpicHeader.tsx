import { ExternalLink, GitBranch, MessagesSquare } from 'lucide-react';
import { useContext } from 'react';
import { Link } from 'react-router';
import styled from 'styled-components';
import { useEpicUsage } from '../../hooks/useEpicUsage';
import { ideaPath } from '../../routes/paths';
import { repoWebUrl } from '../../services/repoUrl';
import { Muted, Row } from '../../styles/ui';
import type { Epic, EpicUsage, FeaturePrState } from '../../types/api';
import { formatTokens, formatUsd } from '../../utils/formatUsage';
import { ProjectContext } from '../layout/ProjectLayout';
import { EpicActions } from './EpicActions';
import { EpicStatusBadge } from './EpicStatusBadge';
import { PRODUCT_REVIEW_TEXT } from './ProductReviewNotice';

const Links = styled(Row)`
  font-size: 12px;
  a { color: ${({ theme }) => theme.colors.primary}; display: inline-flex; align-items: center; gap: 4px; }
`;

const Warning = styled.span`
  color: ${({ theme }) => theme.colors.warning};
`;

/** The feature PR's state as the user follows it: draft while cards run, ready once they are all done (US5). */
export function featurePrLabel(epic: Epic): string {
  const state: FeaturePrState | null | undefined = epic.feature_pr_state;
  if (state === 'merged') return 'PR mergeado';
  if (state === 'closed') return 'PR fechado sem merge';
  if (epic.status === 'ready_for_merge' || epic.status === 'completed') return 'PR pronto para merge';
  return 'PR em rascunho';
}

/** Total tokens and estimated US$ of the epic; "estimativa parcial" when some records have no cost. */
function EpicUsageLine({ usage }: { usage: EpicUsage }) {
  return (
    <Muted aria-label="Consumo do épico">
      Consumo: {formatTokens(usage.tokens.total)} tokens · {formatUsd(usage.cost_usd)} estimados
      {usage.no_data_runs > 0 && <Warning role="status"> · estimativa parcial</Warning>}
    </Muted>
  );
}

/** Title, objective, state (and "Produto em revisão"), links (source idea, feature branch, feature PR) and the
 * archive/delete actions. */
export function EpicHeader({ epic, onDeleted }: { epic: Epic; onDeleted?: () => void }) {
  // The repository is known inside a project page; elsewhere the branch is shown without a link.
  const repoUrl = useContext(ProjectContext)?.project.repo_url;
  // An archived epic shows only its report, so it does not ask for the consumption.
  const usage = useEpicUsage(epic.project_id, epic.id, epic.archived_at === null).data;
  return (
    <Row $justify="space-between" style={{ alignItems: 'flex-start' }}>
      <div style={{ display: 'flex', flexDirection: 'column', gap: 4 }}>
        <Row>
          <h2 style={{ margin: 0 }}>{epic.title}</h2>
          <EpicStatusBadge status={epic.status} archived={epic.archived_at !== null} />
          {epic.product_in_review && !epic.archived_at && (
            <Warning role="status" title={PRODUCT_REVIEW_TEXT} data-testid="product-review-badge">
              Produto em revisão
            </Warning>
          )}
        </Row>
        {epic.objective && <Muted>{epic.objective}</Muted>}
        {usage && <EpicUsageLine usage={usage} />}
        <Links>
          {epic.source_idea_id && (
            <Link to={ideaPath(epic.project_id, epic.source_idea_id)}>
              <MessagesSquare size={13} aria-hidden /> Ver conversa de origem
            </Link>
          )}
          {epic.feature_branch &&
            (repoUrl ? (
              <a href={`${repoWebUrl(repoUrl)}/tree/${epic.feature_branch}`} target="_blank" rel="noreferrer">
                <GitBranch size={13} aria-hidden /> {epic.feature_branch}
              </a>
            ) : (
              <Muted>
                <GitBranch size={13} aria-hidden /> {epic.feature_branch}
              </Muted>
            ))}
          {epic.feature_pr_url && (
            <a href={epic.feature_pr_url} target="_blank" rel="noreferrer">
              <ExternalLink size={13} aria-hidden />{' '}
              {epic.feature_pr_state === 'closed' ? <Warning>{featurePrLabel(epic)}</Warning> : featurePrLabel(epic)}
            </a>
          )}
          {epic.status === 'completed' && epic.completed_at && (
            <Muted>Concluído em {new Date(epic.completed_at).toLocaleString('pt-BR')}</Muted>
          )}
        </Links>
      </div>
      <EpicActions epic={epic} onDeleted={onDeleted} />
    </Row>
  );
}
