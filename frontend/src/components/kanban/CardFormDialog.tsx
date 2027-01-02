import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useContext, useEffect, useState, type FormEvent } from 'react';
import { useBoardColumns } from '../../hooks/useBoards';
import { boardShowsCard, queryKeyPrefixes, queryKeys } from '../../hooks/useWebSocket';
import { api, errorMessage } from '../../services/api';
import { columnWithRole } from '../../utils/boardColumns';
import { cardDraftScope } from './cardDraftScope';
import { githubIssueUrlInput, parseGitHubIssueInput } from '../../services/githubIssue';
import { clearDraft, readDraft, writeDraft } from '../../services/preferences';
import { ProjectContext } from '../layout/ProjectContext';
import { Button, ErrorText, Input, Label, Modal, Notice, Row, Stack, TextArea } from '../ui';
import { CARD_TYPE_LABELS, type CardInput, type CardType, type TaskCard } from '../../types/api';
import { CardRefsPicker } from './CardRefsPicker';

const TITLE_MAX = 300;

/** The four types in contract order, with the pt-BR labels of the shared contract. */
const TYPE_OPTIONS = Object.entries(CARD_TYPE_LABELS) as [CardType, string][];

interface CardDraft {
  title: string;
  description: string;
  epic_id: string;
  type: CardType;
  repository_id?: string;
  github_issue_input?: string;
}

/** Replaces the card in every cached board list of the project that shows it, and drops it from the others. */
export function upsertBoardCard(client: ReturnType<typeof useQueryClient>, card: TaskCard): void {
  for (const [key] of client.getQueriesData<TaskCard[]>({ queryKey: queryKeyPrefixes.board(card.project_id) })) {
    const visible = boardShowsCard(key, card);
    client.setQueryData<TaskCard[]>(key, (old) => {
      if (!old) return old;
      const rest = old.filter((c) => c.id !== card.id);
      return visible ? [...rest, card] : rest;
    });
  }
}

function sameList(a: string[], b: string[]): boolean {
  return a.length === b.length && a.every((item, index) => item === b[index]);
}

/** Only the fields that differ from the card, so an edit never overwrites what it did not change. */
function changes(card: TaskCard, input: CardInput): Partial<CardInput> {
  const diff: Partial<CardInput> = {};
  if (input.title !== card.title) diff.title = input.title;
  if (input.description !== card.description) diff.description = input.description;
  if (input.epic_id !== card.epic_id) diff.epic_id = input.epic_id;
  // Another epic (or none) drops the previous links on the server, so they are compared against none.
  const epicChanged = input.epic_id !== card.epic_id;
  const baseline = (links: string[] | undefined) => (epicChanged ? [] : (links ?? []));
  if (input.decision_keys !== undefined && !sameList(input.decision_keys, baseline(card.decision_keys))) {
    diff.decision_keys = input.decision_keys;
  }
  if (input.requirement_refs !== undefined && !sameList(input.requirement_refs, baseline(card.requirement_refs))) {
    diff.requirement_refs = input.requirement_refs;
  }
  // The type only travels when it changed, so an edit never sends it back unchanged.
  if (input.type !== undefined && input.type !== card.type) diff.type = input.type;
  if (input.repository_id !== undefined && input.repository_id !== card.repository_id) {
    diff.repository_id = input.repository_id;
  }
  const repositoryChanged = diff.repository_id !== undefined;
  if (
    input.github_issue_number !== undefined &&
    (input.github_issue_number !== card.github_issue_number ||
      (repositoryChanged && card.github_issue_number !== null))
  ) {
    diff.github_issue_number = input.github_issue_number;
  }
  return diff;
}

interface Props {
  projectId: string;
  /** Board of a new card (feature 026); ignored when editing `card`. */
  boardId?: string;
  card?: TaskCard;
  /** Pre-fill of a new card opened from an epic decision (AD-511); a saved draft of `draftScope` wins. */
  initialEpicId?: string;
  initialDescription?: string;
  /** Own draft scope, so a shortcut never reads or overwrites the plain Kanban draft of the board. */
  draftScope?: string;
  /** Runs after a successful save, before the dialog closes. */
  onSaved?: (card: TaskCard) => void;
  onClose: () => void;
}

/**
 * Creates a card in the Backlog of `boardId`, standalone or linked to an active epic (FR-011),
 * or edits an idle Backlog card when `card` is given (FR-013). Epic cards live on any board (feature 029).
 */
export function CardFormDialog({
  projectId,
  boardId,
  card,
  initialEpicId,
  initialDescription,
  draftScope: customDraftScope,
  onSaved,
  onClose,
}: Props) {
  const queryClient = useQueryClient();
  const contextProject = useContext(ProjectContext)?.project;
  // New cards keep a draft; editing an existing card starts from it and never drafts (FR-021).
  const draftScope = card ? null : (customDraftScope ?? cardDraftScope(projectId, boardId));
  const draft = draftScope ? readDraft<CardDraft>(draftScope) : null;
  const [title, setTitle] = useState(card?.title ?? draft?.title ?? '');
  const [description, setDescription] = useState(card?.description ?? draft?.description ?? initialDescription ?? '');
  const [epicId, setEpicId] = useState(card?.epic_id ?? draft?.epic_id ?? initialEpicId ?? '');
  // New cards start as Tarefa; an old draft saved without a type falls back to it too.
  const [type, setType] = useState<CardType>(card?.type ?? draft?.type ?? 'task');
  const [repositoryId, setRepositoryId] = useState(card?.repository_id ?? draft?.repository_id ?? '');
  const [issueClearedWarning, setIssueClearedWarning] = useState(false);
  const [decisionKeys, setDecisionKeys] = useState<string[]>(card?.decision_keys ?? []);
  const [requirementRefs, setRequirementRefs] = useState<string[]>(card?.requirement_refs ?? []);
  const [githubIssueInput, setGithubIssueInput] = useState(
    card ? (card.github_issue_number != null ? String(card.github_issue_number) : '') : (draft?.github_issue_input ?? ''),
  );
  useEffect(() => {
    if (draftScope) {
      writeDraft(draftScope, {
        title,
        description,
        epic_id: epicId,
        type,
        ...(repositoryId ? { repository_id: repositoryId } : {}),
        ...(githubIssueInput ? { github_issue_input: githubIssueInput } : {}),
      });
    }
  }, [draftScope, title, description, epicId, type, repositoryId, githubIssueInput]);
  const epics = useQuery({ queryKey: queryKeys.epics(projectId), queryFn: () => api.listEpics(projectId) });
  const boards = useQuery({ queryKey: queryKeys.boards(projectId), queryFn: () => api.listBoards(projectId) });
  const repositories = useQuery({
    queryKey: queryKeys.projectRepositories(projectId),
    queryFn: () => api.listProjectRepositories(projectId),
    initialData: contextProject?.id === projectId ? contextProject.repositories : undefined,
  });
  const epicDetail = useQuery({
    queryKey: queryKeys.epic(projectId, epicId),
    queryFn: () => api.getEpic(projectId, epicId),
    enabled: Boolean(epicId),
  });
  const activeRepositories = (repositories.data ?? []).filter((repo) => repo.unlinked_at == null);
  const targetBoardId = card ? card.board_id : boardId;
  const targetBoard = boards.data?.find((b) => (targetBoardId ? b.id === targetBoardId : b.is_default));
  const boardDefaultRepoId = targetBoard?.default_repository_id ?? null;
  const derivedDefaultRepoId =
    activeRepositories.find((repo) => repo.id === boardDefaultRepoId)?.id ??
    (activeRepositories.length === 1 ? (activeRepositories[0]?.id ?? '') : '');
  const validRepositoryId =
    !card && repositories.data !== undefined && repositoryId && !activeRepositories.some((repo) => repo.id === repositoryId)
      ? ''
      : repositoryId;
  const effectiveRepositoryId = validRepositoryId || card?.repository_id || derivedDefaultRepoId;
  const boardColumns = useBoardColumns(card?.board_id);
  const initialKey = columnWithRole(boardColumns.data?.columns, 'initial')?.key;
  // A card outside the board's initial column (or while columns are unavailable) can no longer change repository.
  const repositoryLocked = Boolean(card && (initialKey === undefined || card.column !== initialKey));
  const isEpicType = type === 'epic';
  const selectedEpic = epics.data?.find((epic) => epic.id === epicId);
  const selectedEpicInvalidForEpicType = Boolean(epicId && selectedEpic?.status === 'completed');
  const missingValidEpic = isEpicType && (!epicId || selectedEpicInvalidForEpicType);
  const parsedIssue = parseGitHubIssueInput(githubIssueInput);
  const issueError = parsedIssue.error;
  const rawIssueUrl = issueError ? null : githubIssueUrlInput(githubIssueInput);
  const githubIssuePayload: number | string | null = rawIssueUrl ?? parsedIssue.value;
  // The epic controller card has no links; the others link only to the epic they belong to.
  const showRefs = Boolean(epicId) && !isEpicType;
  const originalLinks = (card?.decision_keys?.length ?? 0) + (card?.requirement_refs?.length ?? 0);
  const epicChangeClearsLinks = Boolean(card && card.epic_id !== (epicId || null) && originalLinks > 0);
  const handleEpicChange = (nextEpicId: string) => {
    setEpicId(nextEpicId);
    // Links belong to one epic: another one starts empty, and going back to the card's own epic restores them.
    const own = Boolean(card) && nextEpicId === (card?.epic_id ?? '');
    setDecisionKeys(own ? (card?.decision_keys ?? []) : []);
    setRequirementRefs(own ? (card?.requirement_refs ?? []) : []);
  };
  const handleTypeChange = (nextType: CardType) => {
    setType(nextType);
    if (nextType === 'epic' && selectedEpicInvalidForEpicType) {
      setEpicId('');
    }
  };
  const handleRepositoryChange = (nextRepoId: string) => {
    if (nextRepoId !== effectiveRepositoryId && githubIssueInput.trim() !== '') {
      setGithubIssueInput('');
      setIssueClearedWarning(true);
    } else {
      setIssueClearedWarning(false);
    }
    setRepositoryId(nextRepoId);
  };
  const input: CardInput = {
    title: title.trim(),
    description,
    // Creating sends the type, Tarefa included; editing sends it only when it differs.
    type,
    epic_id: epicId || null,
    github_issue_number: githubIssuePayload,
    ...(showRefs ? { decision_keys: decisionKeys, requirement_refs: requirementRefs } : {}),
    ...(!isEpicType && effectiveRepositoryId ? { repository_id: effectiveRepositoryId } : {}),
    ...(!card && boardId ? { board_id: boardId } : {}),
  };

  const save = useMutation({
    mutationFn: () => {
      if (!card) {
        const { decision_keys, requirement_refs, ...rest } = input;
        return api.createProjectCard(projectId, {
          ...rest,
          ...(decision_keys?.length ? { decision_keys } : {}),
          ...(requirement_refs?.length ? { requirement_refs } : {}),
        });
      }
      const diff = changes(card, input);
      return Object.keys(diff).length ? api.updateCard(card.id, diff) : Promise.resolve(card);
    },
    onSuccess: (saved) => {
      if (draftScope) clearDraft(draftScope);
      upsertBoardCard(queryClient, saved);
      onSaved?.(saved);
      onClose();
    },
  });

  const submit = (e: FormEvent) => {
    e.preventDefault();
    if (input.title && !missingValidEpic && !issueError) save.mutate();
  };

  return (
    <Modal title={card ? 'Editar card' : 'Novo card'} onClose={onClose}>
      <Stack as="form" $gap={3} onSubmit={submit}>
        <Label>
          Título
          <Input value={title} onChange={(e) => setTitle(e.target.value)} maxLength={TITLE_MAX} required autoFocus />
        </Label>
        <Label>
          Tipo
          <Input as="select" value={type} onChange={(e) => handleTypeChange(e.target.value as CardType)}>
            {TYPE_OPTIONS.map(([value, label]) => (
              <option key={value} value={value}>
                {label}
              </option>
            ))}
          </Input>
        </Label>
        <Label>
          Descrição
          <TextArea value={description} onChange={(e) => setDescription(e.target.value)} rows={20} />
        </Label>
        <Label>
          Épico
          <Input as="select" value={epicId} onChange={(e) => handleEpicChange(e.target.value)}>
            {isEpicType ? (
              !epicId && (
                <option value="" disabled>
                  Selecione um épico
                </option>
              )
            ) : (
              <option value="">Nenhum</option>
            )}
            {epics.data?.map((epic) => (
              <option key={epic.id} value={epic.id} disabled={isEpicType && epic.status === 'completed'}>
                {epic.title}
              </option>
            ))}
          </Input>
        </Label>
        {missingValidEpic && <ErrorText>Cards do tipo Épico exigem um épico ativo selecionado.</ErrorText>}
        {epicChangeClearsLinks && (
          <Notice $tone="warning" role="status">
            Os vínculos do card com decisões técnicas e requisitos do épico anterior serão removidos ao salvar.
          </Notice>
        )}
        {showRefs && epicDetail.isError && (
          <ErrorText role="alert">Não foi possível carregar as decisões e os requisitos do épico.</ErrorText>
        )}
        {showRefs && epicDetail.data && (
          <CardRefsPicker
            epic={epicDetail.data}
            decisionKeys={decisionKeys}
            requirementRefs={requirementRefs}
            onDecisionKeys={setDecisionKeys}
            onRequirementRefs={setRequirementRefs}
          />
        )}
        {!isEpicType && activeRepositories.length > 0 && (
          <Label>
            Repositório
            <Input
              as="select"
              value={effectiveRepositoryId}
              disabled={repositoryLocked}
              onChange={(e) => handleRepositoryChange(e.target.value)}
            >
              {!effectiveRepositoryId && (
                <option value="" disabled>
                  Selecione um repositório
                </option>
              )}
              {activeRepositories.map((repo) => (
                <option key={repo.id} value={repo.id}>
                  {repo.label}
                </option>
              ))}
            </Input>
          </Label>
        )}
        {issueClearedWarning && (
          <Notice $tone="warning" role="status">
            A issue vinculada foi limpa ao trocar de repositório. Informe uma issue do novo repositório ou salve sem issue.
          </Notice>
        )}
        <Label>
          Issue do GitHub (opcional)
          <Input
            value={githubIssueInput}
            onChange={(e) => {
              setGithubIssueInput(e.target.value);
              if (issueClearedWarning) setIssueClearedWarning(false);
            }}
            placeholder="Ex.: 123, #123 ou URL da issue"
          />
        </Label>
        {issueError && <ErrorText>{issueError}</ErrorText>}
        {save.error && <ErrorText role="alert">{errorMessage(save.error)}</ErrorText>}
        <Row $justify="flex-end">
          <Button type="button" onClick={onClose}>
            Cancelar
          </Button>
          <Button $variant="primary" type="submit" disabled={!input.title || missingValidEpic || Boolean(issueError) || save.isPending}>
            Salvar
          </Button>
        </Row>
      </Stack>
    </Modal>
  );
}
