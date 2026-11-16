import { MessagesSquare } from 'lucide-react';
import { Link } from 'react-router';
import { ideaPath } from '../../routes/paths';
import type { Epic } from '../../types/api';
import { Notice } from '../discover/DiscoverNotices';

export const PRODUCT_REVIEW_TEXT =
  'Produto em revisão: a conversa de produto foi reaberta. O refinamento técnico e a aprovação ficam bloqueados até o PRD novo ser confirmado.';

/** Why the technical actions and the approval are blocked while the product is reopened (recomeçar conversas,
 * D6/D11), with the way back to the product conversation. */
export function ProductReviewNotice({ epic }: { epic: Epic }) {
  return (
    <Notice role="status" data-testid="product-review-notice">
      {PRODUCT_REVIEW_TEXT}
      {epic.source_idea_id && (
        <>
          {' '}
          <Link to={ideaPath(epic.project_id, epic.source_idea_id)}>
            <MessagesSquare size={12} aria-hidden /> Voltar à conversa de produto
          </Link>
        </>
      )}
    </Notice>
  );
}
