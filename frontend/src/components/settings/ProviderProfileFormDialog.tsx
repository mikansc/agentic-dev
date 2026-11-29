import { useMutation, useQueryClient } from '@tanstack/react-query';
import { useId, useState, type ChangeEvent, type FormEvent } from 'react';
import styled from 'styled-components';
import { invalidateProviderProfiles } from '../../hooks/useProviderProfiles';
import { api } from '../../services/api';
import { Button, ErrorText, Input, Label, Muted, Row } from '../../styles/ui';
import type { ProviderKind, ProviderProfile } from '../../types/api';
import { Modal } from '../layout/Modal';
import {
  PROVIDER_OPTIONS,
  profileChanges,
  profileCreateBody,
  profileNameError,
  profileTokenError,
  profileUrlError,
  profileWriteErrors,
  requiresBaseUrl,
  type ProviderForm,
} from './providerRules';

const Select = styled.select`
  width: 100%;
  padding: 8px 10px;
  border-radius: ${({ theme }) => theme.radii.sm};
  border: 1px solid ${({ theme }) => theme.colors.border};
  background: ${({ theme }) => theme.colors.bg};
  color: ${({ theme }) => theme.colors.text};
  &:focus {
    outline: none;
    border-color: ${({ theme }) => theme.colors.primary};
  }
`;

function urlPlaceholder(provider: ProviderKind): string {
  if (provider === 'ollama') return 'http://localhost:11434';
  if (provider === 'anthropic') return 'https://api.z.ai/api/anthropic';
  return 'https://gateway.exemplo.com/v1';
}

/**
 * Registers a profile, or edits `profile`. The token field is always enabled and empty: the stored token never
 * comes back to the browser, and an empty field on edition keeps it (D1).
 */
export function ProviderProfileFormDialog({ profile, onClose }: { profile: ProviderProfile | null; onClose: () => void }) {
  const queryClient = useQueryClient();
  const nameErrorId = useId();
  const providerErrorId = useId();
  const urlHelpId = useId();
  const urlErrorId = useId();
  const tokenErrorId = useId();
  const tokenHelpId = useId();
  const [form, setForm] = useState<ProviderForm>({
    name: profile?.name ?? '',
    provider: profile?.provider ?? 'anthropic',
    base_url: profile?.base_url ?? '',
    token: '',
  });
  const [touched, setTouched] = useState(false);
  const unchanged = profile !== null && Object.keys(profileChanges(profile, form)).length === 0;
  const urlRequired = requiresBaseUrl(form.provider);
  const localErrors = {
    name: profileNameError(form.name),
    base_url: profileUrlError(form.base_url, form.provider),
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
  const providerMessage = serverErrors.provider;
  const urlMessage = (touched && localErrors.base_url) || serverErrors.base_url;
  const tokenMessage = (touched && localErrors.token) || serverErrors.token;
  const urlDescribedBy = [!urlRequired ? urlHelpId : null, urlMessage ? urlErrorId : null].filter(Boolean).join(' ') || undefined;

  const edit = (field: Exclude<keyof ProviderForm, 'provider'>) => (e: ChangeEvent<HTMLInputElement>) => {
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
          Provedor
          <Select
            value={form.provider}
            onChange={(e) => {
              if (save.isPending) return;
              setForm((current) => ({ ...current, provider: e.target.value as ProviderKind }));
              save.reset();
            }}
            aria-invalid={providerMessage ? true : undefined}
            aria-describedby={providerMessage ? providerErrorId : undefined}
          >
            {PROVIDER_OPTIONS.map((option) => (
              <option key={option.value} value={option.value}>
                {option.label}
              </option>
            ))}
          </Select>
        </Label>
        {providerMessage && <ErrorText id={providerErrorId}>{providerMessage}</ErrorText>}
        <Label>
          {urlRequired ? 'URL base' : 'URL base (opcional)'}
          <Input
            type="url"
            value={form.base_url}
            onChange={edit('base_url')}
            placeholder={urlPlaceholder(form.provider)}
            aria-invalid={urlMessage ? true : undefined}
            aria-describedby={urlDescribedBy}
          />
        </Label>
        {!urlRequired && (
          <Muted id={urlHelpId}>
            Em branco, usa o endereço oficial do provedor (informe apenas para gateways ou proxies próprios).
          </Muted>
        )}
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
