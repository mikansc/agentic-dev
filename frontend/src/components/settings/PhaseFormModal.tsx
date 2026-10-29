import { useState, type FormEvent } from 'react';
import { Button, ErrorText, Input, Label, Muted, Row, TextArea } from '../../styles/ui';
import { Modal } from '../layout/Modal';
import { MAX_PHASE_DESCRIPTION, MAX_PHASE_NAME, normalizeDescription, validatePhaseForm } from './phaseRules';

export interface PhaseFormValues {
  name: string;
  description: string | null;
}

interface Props {
  mode: 'add' | 'edit';
  initial?: PhaseFormValues;
  /** Names of the other phases, for the uniqueness rule. */
  otherNames: string[];
  onSubmit: (values: PhaseFormValues) => void;
  onClose: () => void;
}

/** Title and description of a phase; nothing is saved until it is confirmed (research R9). */
export function PhaseFormModal({ mode, initial, otherNames, onSubmit, onClose }: Props) {
  const [name, setName] = useState(initial?.name ?? '');
  const [description, setDescription] = useState(initial?.description ?? '');
  const [touched, setTouched] = useState(false);
  const errors = validatePhaseForm({ name, description, otherNames });
  const invalid = Boolean(errors.name || errors.description);
  const length = description.trim().length;
  // An empty add form is not an error until the user leaves the field.
  const nameError = touched || name !== '' ? errors.name : undefined;

  const submit = (e: FormEvent) => {
    e.preventDefault();
    if (invalid) return;
    const values = { name: name.trim(), description: normalizeDescription(description) };
    if (mode === 'edit' && initial && values.name === initial.name && values.description === (initial.description ?? null)) {
      onClose();
      return;
    }
    onSubmit(values);
  };

  return (
    <Modal title={mode === 'add' ? 'Adicionar fase' : 'Editar fase'} onClose={onClose}>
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
