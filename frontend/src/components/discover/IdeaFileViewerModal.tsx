import { useQuery, useQueryClient } from '@tanstack/react-query';
import { useEffect } from 'react';
import { queryKeys } from '../../hooks/useWebSocket';
import { api, errorCode, errorMessage } from '../../services/api';
import type { IdeaFile } from '../../types/api';
import { Button, ErrorText, LoadingState, Markdown, Modal, Muted, Notice } from '../ui';
import { formatBytes, formatCount } from './ideaContextFiles';

const GONE_TEXT = 'Este arquivo não existe mais: ele foi excluído do contexto da ideia.';

/**
 * A file of the context, read-only, in any stage of the idea. The content is the one thing the idea does not carry,
 * so it is read when the viewer opens and dropped when it closes. It is shown as `untrusted` Markdown: no HTML runs
 * and no image loads, since the file came from outside.
 */
export function IdeaFileViewerModal({ ideaId, file, onClose }: { ideaId: string; file: IdeaFile; onClose: () => void }) {
  const queryClient = useQueryClient();
  const query = useQuery({
    queryKey: queryKeys.ideaFile(ideaId, file.id),
    queryFn: () => api.getIdeaFile(ideaId, file.id),
    gcTime: 0,
    retry: false,
  });
  const gone = errorCode(query.error) === 'not_found';

  // Someone deleted it while it was open: the idea read again so the list stops showing it.
  useEffect(() => {
    if (gone) void queryClient.invalidateQueries({ queryKey: queryKeys.idea(ideaId) });
  }, [gone, ideaId, queryClient]);

  return (
    <Modal title={file.name} onClose={onClose} $size="md">
      <Muted>
        {formatCount(file.char_count)} caracteres · {formatBytes(file.byte_size)} · somente leitura
      </Muted>
      {query.isPending && <LoadingState label="Carregando o arquivo…" />}
      {gone && <Notice $tone="warning">{GONE_TEXT}</Notice>}
      {query.isError && !gone && (
        <>
          <ErrorText role="alert">{errorMessage(query.error)}</ErrorText>
          <div>
            <Button type="button" onClick={() => void query.refetch()} disabled={query.isFetching}>
              Tentar novamente
            </Button>
          </div>
        </>
      )}
      {query.data && <Markdown variant="untrusted">{query.data.content}</Markdown>}
    </Modal>
  );
}
