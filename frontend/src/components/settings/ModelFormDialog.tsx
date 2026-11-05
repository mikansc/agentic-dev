import { useMutation, useQueryClient } from '@tanstack/react-query';
import { useId, useState, type ChangeEvent, type FormEvent } from 'react';
import { invalidateModelQueries } from '../../hooks/useModels';
import { api } from '../../services/api';
import { Button, ErrorText, Input, Label, Muted, Row } from '../../styles/ui';
import type { CatalogModel } from '../../types/api';
import { Modal } from '../layout/Modal';
import { identifierError, modelChanges, modelWriteErrors, titleError, type ModelForm } from './modelRules';

/** Registers a model, or edits `model`. Only the title changing saves right away, with no confirmation. */
export function ModelFormDialog({ model, onClose }: { model: CatalogModel | null; onClose: () => void }) {
  const queryClient = useQueryClient();
  const titleErrorId = useId();
  const identifierErrorId = useId();
  const [form, setForm] = useState<ModelForm>({ title: model?.title ?? '', identifier: model?.identifier ?? '' });
  const [touched, setTouched] = useState(false);
  const changes = model ? modelChanges(model, form) : null;
  const unchanged = changes !== null && Object.keys(changes).length === 0;
  const localErrors = {
    title: titleError(form.title),
    // Identifiers imported out of format stay as they are: only a new value has to follow the rules.
    identifier: !changes || 'identifier' in changes ? identifierError(form.identifier) : null,
  };

  const save = useMutation({
    mutationFn: () =>
      model
        ? api.updateModel(model.id, modelChanges(model, form))
        : api.createModel({ title: form.title.trim(), identifier: form.identifier.trim(), harness: 'claude' }),
    onSuccess: () => {
      invalidateModelQueries(queryClient);
      onClose();
    },
  });
  const serverErrors = save.error ? modelWriteErrors(save.error) : {};
  const titleMessage = (touched && localErrors.title) || serverErrors.title;
  const identifierMessage = (touched && localErrors.identifier) || serverErrors.identifier;

  const edit = (field: keyof ModelForm) => (e: ChangeEvent<HTMLInputElement>) => {
    setForm((current) => ({ ...current, [field]: e.target.value }));
    save.reset();
  };

  const submit = (e: FormEvent) => {
    e.preventDefault();
    setTouched(true);
    if (!unchanged && !localErrors.title && !localErrors.identifier && !save.isPending) save.mutate();
  };

  return (
    <Modal title={model ? `Editar "${model.title}"` : 'Novo modelo'} onClose={onClose}>
      <form onSubmit={submit} noValidate style={{ display: 'flex', flexDirection: 'column', gap: 12 }}>
        <Label>
          Título
          <Input
            value={form.title}
            onChange={edit('title')}
            placeholder="Implementação"
            aria-invalid={titleMessage ? true : undefined}
            aria-describedby={titleMessage ? titleErrorId : undefined}
            autoFocus
          />
        </Label>
        {titleMessage && <ErrorText id={titleErrorId}>{titleMessage}</ErrorText>}
        <Label>
          Identificador do modelo
          <Input
            value={form.identifier}
            onChange={edit('identifier')}
            placeholder="claude-sonnet-5"
            aria-invalid={identifierMessage ? true : undefined}
            aria-describedby={identifierMessage ? identifierErrorId : undefined}
          />
        </Label>
        {identifierMessage && <ErrorText id={identifierErrorId}>{identifierMessage}</ErrorText>}
        <Label>
          Comando do harness
          <Input value="claude" disabled />
        </Label>
        <Muted>Por enquanto, claude é o único harness disponível.</Muted>
        {serverErrors.general && <ErrorText role="alert">{serverErrors.general}</ErrorText>}
        <Row $justify="flex-end">
          <Button type="button" onClick={onClose}>
            Cancelar
          </Button>
          <Button $variant="primary" type="submit" disabled={unchanged || save.isPending}>
            Salvar
          </Button>
        </Row>
      </form>
    </Modal>
  );
}
