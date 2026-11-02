import { ExternalLink, GitBranch, MessagesSquare } from 'lucide-react';
import { Link } from 'react-router';
import styled from 'styled-components';
import { ideaPath } from '../../routes/paths';
import { Muted, Row } from '../../styles/ui';
import type { Epic, FeaturePrState } from '../../types/api';
import { EpicActions } from './EpicActions';
import { EpicStatusBadge } from './EpicStatusBadge';

const Links = styled(Row)`
  font-size: 12px;
  a { color: ${({ theme }) => theme.colors.primary}; display: inline-flex; align-items: center; gap: 4px; }
`;

const PR_STATE: Record<FeaturePrState, string> = {
  open: 'aberto',
  closed: 'fechado sem merge',
  merged: 'mergeado',
};

/** Title, objective, state, links (source idea, feature branch, feature PR) and the archive/delete actions. */
export function EpicHeader({ epic, onDeleted }: { epic: Epic; onDeleted?: () => void }) {
  return (
    <Row $justify="space-between" style={{ alignItems: 'flex-start' }}>
      <div style={{ display: 'flex', flexDirection: 'column', gap: 4 }}>
        <Row>
          <h2 style={{ margin: 0 }}>{epic.title}</h2>
          <EpicStatusBadge status={epic.status} archived={epic.archived_at !== null} />
        </Row>
        {epic.objective && <Muted>{epic.objective}</Muted>}
        <Links>
          {epic.source_idea_id && (
            <Link to={ideaPath(epic.project_id, epic.source_idea_id)}>
              <MessagesSquare size={13} aria-hidden /> Ver conversa de origem
            </Link>
          )}
          {epic.feature_branch && (
            <Muted>
              <GitBranch size={13} aria-hidden /> {epic.feature_branch}
            </Muted>
          )}
          {epic.feature_pr_url && (
            <a href={epic.feature_pr_url} target="_blank" rel="noreferrer">
              <ExternalLink size={13} aria-hidden /> PR de feature
              {epic.feature_pr_state ? ` (${PR_STATE[epic.feature_pr_state]})` : ''}
            </a>
          )}
        </Links>
      </div>
      <EpicActions epic={epic} onDeleted={onDeleted} />
    </Row>
  );
}
