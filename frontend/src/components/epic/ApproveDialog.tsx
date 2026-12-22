import { CheckCircle2, GitBranch } from 'lucide-react';
import { useState } from 'react';
import { defaultBoard, useBoards } from '../../hooks/useBoards';
import type { Epic, EpicRepository } from '../../types/api';
import { ConfirmDialog, InlineCode, Label, Muted, Notice, PlainList, Row, Select, Stack, Text } from '../ui';

interface Props {
  epic: Epic;
  pending: boolean;
  error: string | null;
  onConfirm: (boardId: string) => void;
  onClose: () => void;
}

export const NO_AFFECTED_TEXT =
  'Nenhuma decisão técnica cita um repositório do projeto, então não há o que preparar. Revise as decisões para indicar os repositórios afetados.';

/** What the approval does in one repository: a new branch from its base, or an update of its ADRs (D13). */
export function preparationLabel(repo: EpicRepository): string {
  return repo.action === 'update_adrs'
    ? `atualiza as ADRs da branch existente (${repo.adr_dir})`
    : `branch nova a partir de ${repo.default_branch}, ADRs em ${repo.adr_dir} e PR em rascunho`;
}

/**
 * "Aprovar épico": the repositories the approval prepares (a new branch or an ADR update, epic 1e9a218d, D11),
 * the project-level decisions whose ADR goes to each of them (D10), and the board that receives the cards, the
 * default one preselected (FR-019).
 */
export function ApproveDialog({ epic, pending, error, onConfirm, onClose }: Props) {
  const boards = useBoards(epic.project_id);
  const [chosen, setChosen] = useState<string | null>(null);
  const boardId = chosen ?? epic.target_board_id ?? defaultBoard(boards.data)?.id ?? '';
  const projectDecisions = epic.decisions.filter((d) => d.current.repositories.length === 0);
  const nothingToPrepare = epic.repositories.length === 0;
  return (
    <ConfirmDialog
      title={`Aprovar "${epic.title}"`}
      message="Aprovar registra quem aprovou e prepara o épico, um repositório por vez: feature branch com as ADRs, PR de feature e os cards das decisões no Backlog do quadro escolhido."
      confirmLabel="Aprovar épico"
      confirmIcon={<CheckCircle2 size={14} aria-hidden />}
      pending={!boardId || pending || nothingToPrepare}
      error={error}
      onConfirm={() => onConfirm(boardId)}
      onCancel={onClose}
    >
      <Stack $gap={3}>
        {nothingToPrepare ? (
          <Notice $tone="warning" role="status">
            {NO_AFFECTED_TEXT}
          </Notice>
        ) : (
          <Stack as="section" $gap={1} aria-label="Repositórios a preparar">
            <Text $weight={600}>Repositórios a preparar</Text>
            <PlainList $gap={1}>
              {epic.repositories.map((repo) => (
                <Row as="li" $gap={2} key={repo.repository_id}>
                  <GitBranch size={13} aria-hidden />
                  <Text $weight={600}>{repo.label}</Text> <Muted>{preparationLabel(repo)}</Muted>
                </Row>
              ))}
            </PlainList>
            {epic.feature_branch && (
              <Muted>
                Branch do épico: <InlineCode>{epic.feature_branch}</InlineCode>
              </Muted>
            )}
          </Stack>
        )}
        {projectDecisions.length > 0 && (
          <Stack as="section" $gap={1} aria-label="Decisões do projeto">
            <Text $weight={600}>Decisões do projeto</Text>
            <Muted>Sem repositório próprio: a ADR vai para cada repositório preparado e para o corpo dos PRs.</Muted>
            <PlainList $gap={1}>
              {projectDecisions.map((d) => (
                <li key={d.key}>
                  <Text $weight={600}>{d.key}</Text> {d.current.title}
                </li>
              ))}
            </PlainList>
          </Stack>
        )}
        <Label>
          Quadro dos cards
          <Select value={boardId} onChange={(e) => setChosen(e.target.value)} disabled={!boards.data}>
            {(boards.data ?? []).map((board) => (
              <option key={board.id} value={board.id}>
                {board.name}
                {board.is_default ? ' (padrão)' : ''}
              </option>
            ))}
          </Select>
        </Label>
      </Stack>
    </ConfirmDialog>
  );
}
