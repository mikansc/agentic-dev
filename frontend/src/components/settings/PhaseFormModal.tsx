import { useState, type FormEvent } from 'react';
import { Button, ErrorText, Input, Label, Muted, Row, TextArea } from '../../styles/ui';
import { PHASE_NOUN, type RowNoun } from './PhaseCardRow';
import { Modal } from '../layout/Modal';
import { HELP_CONSUMES, HELP_PRODUCES, HINT_INITIAL, HINT_NO_AGENTS } from '../boards/handoff';
import { MAX_PHASE_DESCRIPTION, MAX_PHASE_NAME, normalizeDescription, validatePhaseForm } from './phaseRules';

export interface PhaseFormValues {
  name: string;
  description: string | null;
  /** Columns only (feature 026): move the card on when the column's agents succeed. */
  auto_advance?: boolean;
  /** Columns only (AD-94): the column ends with a summary for the next one. */
  handoff_produces?: boolean;
  /** Columns only (AD-94): the first agent gets the summary of the previous column. */
  handoff_consumes?: boolean;
}

interface Props {
  mode: 'add' | 'edit';
  initial?: PhaseFormValues;
  /** Names of the other phases, for the uniqueness rule. */
  otherNames: string[];
  /** Phases by default; the columns of a board reuse the form (feature 026). */
  noun?: RowNoun;
  /** Shows the "Avançar automaticamente" switch (columns other than the final one). */
  withAutoAdvance?: boolean;
  /** Shows the "Produz handoff" and "Consome handoff" switches (columns, independent of `withAutoAdvance`). */
  handoff?: { initialColumn: boolean; hasAgents: boolean };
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
  handoff,
  onSubmit,
  onClose,
}: Props) {
  const [name, setName] = useState(initial?.name ?? '');
  const [description, setDescription] = useState(initial?.description ?? '');
  const [autoAdvance, setAutoAdvance] = useState(initial?.auto_advance ?? false);
  const [produces, setProduces] = useState(initial?.handoff_produces ?? false);
  const [consumes, setConsumes] = useState(initial?.handoff_consumes ?? false);
  const [touched, setTouched] = useState(false);
  const errors = validatePhaseForm({ name, description, otherNames, noun: noun.one });
  const invalid = Boolean(errors.name || errors.description);
  const length = description.trim().length;
  // An empty add form is not an error until the user leaves the field.
  const nameError = touched || name !== '' ? errors.name : undefined;
  // Producing needs agents, but a flag already on can still be turned off (RF-06).
  const producesHint = handoff?.initialColumn
    ? HINT_INITIAL
    : handoff && !handoff.hasAgents && !produces
      ? HINT_NO_AGENTS
      : undefined;
  const consumesHint = handoff?.initialColumn ? HINT_INITIAL : undefined;

  const submit = (e: FormEvent) => {
    e.preventDefault();
    if (invalid) return;
    const values: PhaseFormValues = {
      name: name.trim(),
      description: normalizeDescription(description),
      ...(withAutoAdvance ? { auto_advance: autoAdvance } : {}),
      ...(handoff ? { handoff_produces: produces, handoff_consumes: consumes } : {}),
    };
    const sameAuto = !withAutoAdvance || autoAdvance === (initial?.auto_advance ?? false);
    const sameHandoff =
      !handoff ||
      (produces === (initial?.handoff_produces ?? false) && consumes === (initial?.handoff_consumes ?? false));
    if (
      mode === 'edit' &&
      initial &&
      values.name === initial.name &&
      values.description === (initial.description ?? null) &&
      sameAuto &&
      sameHandoff
    ) {
      onClose();
      return;
    }
    onSubmit(values);
  };

  return (
    <Modal title={`${mode === 'add' ? 'Adicionar' : 'Editar'} ${noun.one}`} onClose={onClose}>
      <form onSubmit={submit} style={{ display: 'flex', flexDirection: 'column', gap: 12 }}>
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
        {withAutoAdvance && (
          <label style={{ display: 'inline-flex', alignItems: 'center', gap: 6 }}>
            <input type="checkbox" checked={autoAdvance} onChange={(e) => setAutoAdvance(e.target.checked)} />
            Avançar automaticamente
          </label>
        )}
        {withAutoAdvance && (
          <Muted>Quando os agentes terminam com sucesso, o card vai para a próxima coluna do quadro.</Muted>
        )}
        {handoff && (
          <>
            <HandoffSwitch
              id="phase-form-produces"
              label="Produz handoff"
              help={HELP_PRODUCES}
              hint={producesHint}
              checked={produces}
              onChange={setProduces}
            />
            <HandoffSwitch
              id="phase-form-consumes"
              label="Consome handoff"
              help={HELP_CONSUMES}
              hint={consumesHint}
              checked={consumes}
              onChange={setConsumes}
            />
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
      </form>
    </Modal>
  );
}

/** One handoff checkbox with its help line; a hint, when given, disables it and says why. */
function HandoffSwitch({
  id,
  label,
  help,
  hint,
  checked,
  onChange,
}: {
  id: string;
  label: string;
  help: string;
  hint?: string;
  checked: boolean;
  onChange: (checked: boolean) => void;
}) {
  return (
    <>
      <label title={hint} style={{ display: 'inline-flex', alignItems: 'center', gap: 6 }}>
        <input
          type="checkbox"
          checked={checked}
          disabled={hint !== undefined}
          aria-describedby={hint ? `${id}-help ${id}-hint` : `${id}-help`}
          onChange={(e) => onChange(e.target.checked)}
        />
        {label}
      </label>
      <Muted id={`${id}-help`}>{help}</Muted>
      {hint && <Muted id={`${id}-hint`}>{hint}</Muted>}
    </>
  );
}
