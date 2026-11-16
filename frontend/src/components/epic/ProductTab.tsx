import { useMutation, useQueryClient } from '@tanstack/react-query';
import { Pencil, Save } from 'lucide-react';
import { useState } from 'react';
import { queryKeys } from '../../hooks/useWebSocket';
import { api, errorMessage } from '../../services/api';
import { authorLabel } from '../../services/authorship';
import { Button, ErrorText, Muted, Panel, Row, TextArea } from '../../styles/ui';
import type { Epic } from '../../types/api';
import { CopyMarkdownButton } from '../common/CopyMarkdownButton';
import { Markdown } from '../common/Markdown';
import { ProductReviewNotice } from './ProductReviewNotice';

function formatDate(iso: string | null): string {
  return iso ? new Date(iso).toLocaleString('pt-BR', { dateStyle: 'short', timeStyle: 'short' }) : '';
}

/** The epic's PRD and its approval (the first gate); editable only while the epic is being planned. While the
 * product is in review, the approved PRD stays here and the notice leads back to the product conversation. */
export function ProductTab({ epic }: { epic: Epic }) {
  const queryClient = useQueryClient();
  const [draft, setDraft] = useState<string | null>(null);
  const editable = epic.status === 'planning' && epic.archived_at === null;
  const save = useMutation({
    mutationFn: (prd: string) => api.updateEpic(epic.project_id, epic.id, { prd }),
    onSuccess: (data) => {
      queryClient.setQueryData(queryKeys.epic(epic.project_id, epic.id), data);
      setDraft(null);
    },
  });

  return (
    <Panel style={{ display: 'flex', flexDirection: 'column', gap: 12 }}>
      {epic.product_in_review && !epic.archived_at && <ProductReviewNotice epic={epic} />}
      <Row $justify="space-between">
        <Muted>
          {epic.prd_approved_at
            ? `PRD aprovado por ${authorLabel(epic.prd_approved_by, false)} em ${formatDate(epic.prd_approved_at)}`
            : 'PRD ainda não aprovado'}
        </Muted>
        <Row>
          {draft === null && epic.prd && <CopyMarkdownButton text={epic.prd} />}
          {editable && draft === null && (
            <Button onClick={() => setDraft(epic.prd)}>
              <Pencil size={14} /> Editar PRD
            </Button>
          )}
        </Row>
      </Row>
      {draft === null ? (
        epic.prd ? (
          <Markdown>{epic.prd}</Markdown>
        ) : (
          <Muted>Este épico ainda não tem PRD.</Muted>
        )
      ) : (
        <>
          <TextArea aria-label="PRD" rows={20} value={draft} onChange={(e) => setDraft(e.target.value)} />
          {save.error && <ErrorText role="alert">{errorMessage(save.error)}</ErrorText>}
          <Row $justify="flex-end">
            <Button type="button" onClick={() => setDraft(null)}>
              Cancelar
            </Button>
            <Button $variant="primary" onClick={() => save.mutate(draft)} disabled={save.isPending}>
              <Save size={14} /> Salvar PRD
            </Button>
          </Row>
        </>
      )}
    </Panel>
  );
}
