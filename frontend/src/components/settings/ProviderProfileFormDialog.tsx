import { useMutation, useQueryClient } from '@tanstack/react-query';
import { useId, useState, type ChangeEvent, type FormEvent } from 'react';
import { invalidateProviderProfiles } from '../../hooks/useProviderProfiles';
import { api } from '../../services/api';
import { Button, ErrorText, Input, Label, Muted, Row } from '../../styles/ui';
import type { ProviderProfile } from '../../types/api';
import { Modal } from '../layout/Modal';
import {
  profileChanges,
  profileCreateBody,
  profileNameError,
  profileTokenError,
  profileUrlError,
  profileWriteErrors,
  type ProviderForm,
} from './providerRules';

/**
 * Registers a profile, or edits `profile`. The token field is always enabled and empty: the stored token never
 * comes back to the browser, and an empty field on edition keeps it (D1).
 */
export function ProviderProfileFormDialog({ profile, onClose }: { profile: ProviderProfile | null; onClose: () => void }) {
  const queryClient = useQueryClient();
  const nameErrorId = useId();
  const urlErrorId = useId();
  const tokenErrorId = useId();
  const tokenHelpId = useId();
  const [form, setForm] = useState<ProviderForm>({ name: profile?.name ?? '', base_url: profile?.base_url ?? '', token: '' });
  const [touched, setTouched] = useState(false);
  const unchanged = profile !== null && Object.keys(profileChanges(profile, form)).length === 0;
  const localErrors = {
    name: profileNameError(form.name),
    base_url: profileUrlError(form.base_url),
    token: profileTokenError(form.token, profile === null),
  };

  const save = useMutation({
    mutationFn: () =>
      profile ? api.updateProviderProfile(profile.id, profileChanges(profile, form)) : api.createProviderProfile(profileCreateBody(form)),
    onSuccess: () => {
      invalidateProviderProfiles(queryClient);
      onClose();
    },
  });
  const serverErrors = save.error ? profileWriteErrors(save.error) : {};
  const nameMessage = (touched && localErrors.name) || serverErrors.name;
  const urlMessage = (touched && localErrors.base_url) || serverErrors.base_url;
  const tokenMessage = (touched && localErrors.token) || serverErrors.token;

  const edit = (field: keyof ProviderForm) => (e: ChangeEvent<HTMLInputElement>) => {
    if (save.isPending) return;
    setForm((current) => ({ ...current, [field]: e.target.value }));
    save.reset();
  };

  const submit = (e: FormEvent) => {
    e.preventDefault();
    setTouched(true);
    if (unchanged || localErrors.name || localErrors.base_url || localErrors.token || save.isPending) return;
    save.mutate();
  };

  return (
    <Modal title={profile ? `Editar "${profile.name}"` : 'Novo perfil de provedor'} onClose={onClose}>
      <form onSubmit={submit} noValidate style={{ display: 'flex', flexDirection: 'column', gap: 12 }}>
        <Label>
          Nome
          <Input
            value={form.name}
            onChange={edit('name')}
            placeholder="GLM"
            aria-invalid={nameMessage ? true : undefined}
            aria-describedby={nameMessage ? nameErrorId : undefined}
            autoFocus
          />
        </Label>
        {nameMessage && <ErrorText id={nameErrorId}>{nameMessage}</ErrorText>}
        <Label>
          URL
          <Input
            type="url"
            value={form.base_url}
            onChange={edit('base_url')}
            placeholder="https://api.z.ai/api/anthropic"
            aria-invalid={urlMessage ? true : undefined}
            aria-describedby={urlMessage ? urlErrorId : undefined}
          />
        </Label>
        {urlMessage && <ErrorText id={urlErrorId}>{urlMessage}</ErrorText>}
        <Label>
          Token
          <Input
            type="password"
            value={form.token}
            onChange={edit('token')}
            autoComplete="new-password"
            aria-invalid={tokenMessage ? true : undefined}
            aria-describedby={tokenMessage ? `${tokenHelpId} ${tokenErrorId}` : tokenHelpId}
          />
        </Label>
        <Muted id={tokenHelpId}>
          {profile
            ? `deixe em branco para manter o atual${profile.token_configured ? '' : ' (nenhum token configurado)'}`
            : 'O token fica salvo criptografado e não pode ser lido depois.'}
        </Muted>
        {tokenMessage && <ErrorText id={tokenErrorId}>{tokenMessage}</ErrorText>}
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
