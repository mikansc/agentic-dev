import { useState, type FormEvent } from 'react';
import type { ColumnRole } from '../../types/api';
import {
  Button,
  CheckboxField,
  ErrorText,
  Input,
  Label,
  Modal,
  Muted,
  Row,
  SegmentedControl,
  Stack,
  SwitchField,
  TextArea,
  Tooltip,
} from '../ui';
import { PHASE_NOUN, type RowNoun } from './PhaseCardRow';
import { MAX_PHASE_DESCRIPTION, MAX_PHASE_NAME, normalizeDescription, validatePhaseForm } from './phaseRules';

export interface PhaseFormValues {
  name: string;
  description: string | null;
  /** Columns only (feature 026): move the card on when the column's agents succeed. */
  auto_advance?: boolean;
  /** Columns of a board (issue #681): the column's role and, on the final one, its two options. */
  role?: ColumnRole;
  auto_merge?: boolean;
  auto_archive?: boolean;
  /** Columns of a board (issue #683): open/reuse the card's PR before the column's agents run. */
  open_pr?: boolean;
}

const ROLE_OPTIONS = [
  { value: 'free', label: 'Livre' },
  { value: 'initial', label: 'Inicial' },
  { value: 'final', label: 'Final' },
] as const;

interface Props {
  mode: 'add' | 'edit';
  initial?: PhaseFormValues;
  /** Names of the other phases, for the uniqueness rule. */
  otherNames: string[];
  /** Phases by default; the columns of a board reuse the form (feature 026). */
  noun?: RowNoun;
  /** Shows the "Avançar automaticamente" switch (columns other than the final one). */
  withAutoAdvance?: boolean;
  /** Shows the role of a board column: a free column may become the initial or the final one (issue #681). */
  withRole?: boolean;
  /** Shows the "Abrir PR" switch (issue #683). */
  withOpenPr?: boolean;
  /** Name of the other column where "Abrir PR" is already active; disables the switch with a tooltip. */
  openPrTakenBy?: string | null;
  onSubmit: (values: PhaseFormValues) => void;
  onClose: () => void;
}

/** Title and description of a phase; nothing is saved until it is confirmed (research R9). */
export function PhaseFormModal({
  mode,
  initial,
  otherNames,
  noun = PHASE_NOUN,
  withAutoAdvance = false,
  withRole = false,
  withOpenPr = false,
  openPrTakenBy = null,
  onSubmit,
  onClose,
}: Props) {
  const [name, setName] = useState(initial?.name ?? '');
  const [description, setDescription] = useState(initial?.description ?? '');
  const [autoAdvance, setAutoAdvance] = useState(initial?.auto_advance ?? false);
  const currentRole = initial?.role ?? 'free';
  const [role, setRole] = useState<ColumnRole>(currentRole);
  const [autoMerge, setAutoMerge] = useState(initial?.auto_merge ?? true);
  const [autoArchive, setAutoArchive] = useState(initial?.auto_archive ?? true);
  const [openPr, setOpenPr] = useState(initial?.open_pr ?? false);
  const [touched, setTouched] = useState(false);
  const showRole = withRole && mode === 'edit';
  const showFinalOptions = showRole && role === 'final';
  const showAutoAdvance = withAutoAdvance && role !== 'final';
  const openPrDisabled = Boolean(openPrTakenBy) && !openPr;
  const errors = validatePhaseForm({ name, description, otherNames, noun: noun.one });
  const invalid = Boolean(errors.name || errors.description);
  const length = description.trim().length;
  // An empty add form is not an error until the user leaves the field.
  const nameError = touched || name !== '' ? errors.name : undefined;

  const submit = (e: FormEvent) => {
    e.preventDefault();
    if (invalid) return;
    const values: PhaseFormValues = {
      name: name.trim(),
      description: normalizeDescription(description),
      ...(withAutoAdvance ? { auto_advance: autoAdvance && role !== 'final' } : {}),
      ...(showRole ? { role } : {}),
      ...(showFinalOptions ? { auto_merge: autoMerge, auto_archive: autoArchive } : {}),
      ...(withOpenPr ? { open_pr: openPr } : {}),
    };
    const sameAuto = !withAutoAdvance || values.auto_advance === (initial?.auto_advance ?? false);
    const sameOpenPr = !withOpenPr || values.open_pr === (initial?.open_pr ?? false);
    const sameRole =
      !showRole ||
      (role === currentRole &&
        (!showFinalOptions ||
          (autoMerge === (initial?.auto_merge ?? false) && autoArchive === (initial?.auto_archive ?? false))));
    if (
      mode === 'edit' &&
      initial &&
      values.name === initial.name &&
      values.description === (initial.description ?? null) &&
      sameAuto &&
      sameRole &&
      sameOpenPr
    ) {
      onClose();
      return;
    }
    onSubmit(values);
  };

  return (
    <Modal title={`${mode === 'add' ? 'Adicionar' : 'Editar'} ${noun.one}`} onClose={onClose}>
      <form onSubmit={submit}>
        <Stack $gap={3}>
          <Label>
            Título
            <Input
              autoFocus
              value={name}
              maxLength={MAX_PHASE_NAME}
              aria-invalid={nameError ? true : undefined}
              aria-describedby={nameError ? 'phase-form-name-error' : undefined}
              onBlur={() => setTouched(true)}
              onChange={(e) => setName(e.target.value)}
            />
          </Label>
          {nameError && <ErrorText id="phase-form-name-error">{nameError}</ErrorText>}
          <Label>
            Descrição
            <TextArea
              rows={2}
              value={description}
              aria-invalid={errors.description ? true : undefined}
              aria-describedby="phase-form-description-count"
              onChange={(e) => setDescription(e.target.value)}
            />
          </Label>
          {errors.description ? (
            <ErrorText id="phase-form-description-count">
              {length}/{MAX_PHASE_DESCRIPTION} · {errors.description}
            </ErrorText>
          ) : (
            <Muted id="phase-form-description-count">
              {length}/{MAX_PHASE_DESCRIPTION}
            </Muted>
          )}
          {showRole && currentRole === 'free' && (
            <Label as="div">
              Papel da coluna
              <SegmentedControl
                aria-label="Papel da coluna"
                options={ROLE_OPTIONS}
                value={role}
                onChange={(value) => {
                  const next = value as ColumnRole;
                  // A column that becomes final starts with both options on, like the default board's last column.
                  if (next === 'final' && role !== 'final') {
                    setAutoMerge(true);
                    setAutoArchive(true);
                  }
                  setRole(next);
                }}
              />
              {role === 'initial' && (
                <Muted>Os cards novos passam a entrar aqui; a coluna inicial atual vira livre.</Muted>
              )}
              {role === 'final' && <Muted>A coluna final atual vira livre.</Muted>}
            </Label>
          )}
          {showRole && currentRole === 'initial' && (
            <Muted>Coluna inicial: os cards novos entram aqui. Para trocar, torne outra coluna a inicial.</Muted>
          )}
          {showRole && currentRole === 'final' && (
            <Muted>Coluna final. Para trocar, torne outra coluna a final.</Muted>
          )}
          {showFinalOptions && (
            <>
              <SwitchField
                label="Mesclar o PR automaticamente"
                description="Ao entrar na coluna, o PR de um card de épico é mesclado na feature branch."
                checked={autoMerge}
                onChange={(e) => setAutoMerge(e.target.checked)}
              />
              <SwitchField
                label="Arquivar automaticamente"
                description="O card é arquivado ao terminar com sucesso, ou ao entrar na coluna sem agentes."
                checked={autoArchive}
                onChange={(e) => setAutoArchive(e.target.checked)}
              />
            </>
          )}
          {withOpenPr && (
            <Tooltip content={openPrDisabled && openPrTakenBy ? `Ativa em ${openPrTakenBy}` : null} focusable={false}>
              <SwitchField
                label="Abrir PR"
                description="Ao entrar na coluna, antes dos agentes, abre ou reaproveita o PR do card."
                checked={openPr}
                disabled={openPrDisabled}
                onChange={(e) => setOpenPr(e.target.checked)}
              />
            </Tooltip>
          )}
          {showAutoAdvance && (
            <>
              <CheckboxField
                label="Avançar automaticamente"
                checked={autoAdvance}
                onChange={(e) => setAutoAdvance(e.target.checked)}
              />
              <Muted>Quando os agentes terminam com sucesso, o card vai para a próxima coluna do quadro.</Muted>
            </>
          )}
          <Row $justify="flex-end">
            <Button type="button" onClick={onClose}>
              Cancelar
            </Button>
            <Button $variant="primary" type="submit" disabled={invalid}>
              {mode === 'add' ? 'Adicionar' : 'Salvar'}
            </Button>
          </Row>
        </Stack>
      </form>
    </Modal>
  );
}
