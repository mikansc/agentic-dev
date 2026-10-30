import { useMutation, useQueryClient } from '@tanstack/react-query';
import { useEffect, useState, type KeyboardEvent } from 'react';
import styled from 'styled-components';
import { queryKeys } from '../../hooks/useWebSocket';
import { api, errorMessage } from '../../services/api';
import { ErrorText, Input, Label, Muted, Row, TextArea } from '../../styles/ui';
import type { Board } from '../../types/api';
import { BOARD_DESCRIPTION_MAX, BOARD_NAME_MAX } from './NewBoardDialog';

const PrefixChip = styled.span`
  font-family: ${({ theme }) => theme.font.mono};
  font-size: 12px;
  padding: 2px 8px;
  border-radius: 999px;
  background: ${({ theme }) => theme.colors.surfaceRaised};
  color: ${({ theme }) => theme.colors.textMuted};
`;

type Field = 'name' | 'description';

/**
 * Title and description of a board, edited in place and saved on blur or Enter; Esc puts back the saved
 * value (feature 026, FR-032). The prefix is read-only.
 */
export function BoardHeaderForm({ board }: { board: Board }) {
  const queryClient = useQueryClient();
  const [name, setName] = useState(board.name);
  const [description, setDescription] = useState(board.description ?? '');
  const [saved, setSaved] = useState(false);
  useEffect(() => setName(board.name), [board.name]);
  useEffect(() => setDescription(board.description ?? ''), [board.description]);

  const save = useMutation({
    mutationFn: (body: { name?: string; description?: string | null }) => api.updateBoard(board.id, body),
    onSuccess: () => {
      setSaved(true);
      void queryClient.invalidateQueries({ queryKey: queryKeys.boards(board.project_id) });
    },
    onError: () => {
      setName(board.name);
      setDescription(board.description ?? '');
    },
  });

  const commit = (field: Field) => {
    if (field === 'name') {
      const value = name.trim();
      if (!value || value === board.name) return setName(board.name);
      save.mutate({ name: value });
    } else {
      const value = description.trim() || null;
      if (value === (board.description ?? null)) return;
      save.mutate({ description: value });
    }
  };
  const keys = (field: Field) => (e: KeyboardEvent<HTMLInputElement | HTMLTextAreaElement>) => {
    if (e.key === 'Escape') {
      e.preventDefault();
      if (field === 'name') setName(board.name);
      else setDescription(board.description ?? '');
    } else if (e.key === 'Enter' && (field === 'name' || !e.shiftKey)) {
      e.preventDefault();
      (e.target as HTMLElement).blur();
    }
  };

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
      <Row $justify="space-between">
        <Label style={{ flex: 1 }}>
          Título
          <Input
            value={name}
            maxLength={BOARD_NAME_MAX}
            onChange={(e) => setName(e.target.value)}
            onBlur={() => commit('name')}
            onKeyDown={keys('name')}
          />
        </Label>
        <Label>
          Prefixo
          <PrefixChip aria-label={`Prefixo ${board.prefix}`}>{board.prefix}</PrefixChip>
        </Label>
      </Row>
      <Label>
        Descrição
        <TextArea
          rows={2}
          value={description}
          maxLength={BOARD_DESCRIPTION_MAX}
          onChange={(e) => setDescription(e.target.value)}
          onBlur={() => commit('description')}
          onKeyDown={keys('description')}
        />
      </Label>
      <Muted aria-live="polite">{save.isPending ? 'Salvando…' : saved && !save.error ? 'Salvo' : ''}</Muted>
      {save.error && <ErrorText role="alert">{errorMessage(save.error)}</ErrorText>}
    </div>
  );
}
