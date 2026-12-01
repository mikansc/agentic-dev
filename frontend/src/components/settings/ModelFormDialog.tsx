import { useMutation, useQueryClient } from '@tanstack/react-query';
import { useId, useState, type ChangeEvent, type FormEvent } from 'react';
import styled from 'styled-components';
import { invalidateModelQueries, useHarnesses, useProviderProfiles } from '../../hooks/useModels';
import { api, errorMessage } from '../../services/api';
import { Button, ErrorText, Input, Label, Muted, Row } from '../../styles/ui';
import type { CatalogModel, CatalogModelUsage, InstructorMode, ModelHarness } from '../../types/api';
import { Modal } from '../layout/Modal';
import { ModelImpactDialog } from './ModelImpactDialog';
import { ToolUseWarning } from './ToolUseWarning';
import {
  INSTRUCTOR_MODE_OPTIONS,
  compatibleProfiles,
  getHarnessInfo,
  harnessOptions,
  identifierError,
  initialForm,
  modelChanges,
  modelCreation,
  modelWriteErrors,
  pricesError,
  providerProfileError,
  supportsStructuredOutput,
  titleError,
  type ModelForm,
} from './modelRules';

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
  &:disabled {
    opacity: 0.6;
    cursor: not-allowed;
  }
`;

const PriceRow = styled.div`
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 12px;
`;

/**
 * Registers a model, or edits `model`. A new identifier or provider profile of a model in use shows its impact
 * first; a title, instructor mode or price just saves. Only reached with `settings.manage`, which the profiles list needs.
 */
export function ModelFormDialog({ model, onClose }: { model: CatalogModel | null; onClose: () => void }) {
  const queryClient = useQueryClient();
  const titleErrorId = useId();
  const identifierErrorId = useId();
  const profileErrorId = useId();
  const pricesErrorId = useId();
  const profiles = useProviderProfiles(true);
  const harnesses = useHarnesses().data;
  const [form, setForm] = useState<ModelForm>(initialForm(model));
  const [touched, setTouched] = useState(false);
  const [impact, setImpact] = useState<CatalogModelUsage[] | null>(null);
  const harnessSelectOptions = harnessOptions(harnesses);
  const selectedHarness = getHarnessInfo(form.harness, harnesses);
  const profilePolicy = selectedHarness?.profile_policy ?? 'optional';
  const showStructuredMode = supportsStructuredOutput(form.harness, harnesses);
  const changes = model ? modelChanges(model, form) : null;
  const unchanged = changes !== null && Object.keys(changes).length === 0;
  const identifierChanged = changes !== null && 'identifier' in changes;
  // A new profile changes what the agents run against, like a new identifier.
  const needsImpact = identifierChanged || (changes !== null && 'provider_profile_id' in changes);
  const localErrors = {
    title: titleError(form.title),
    // Identifiers imported out of format stay as they are: only a new value has to follow the rules.
    identifier: !changes || identifierChanged ? identifierError(form.identifier) : null,
    providerProfile: providerProfileError(form.harness, form.providerProfileId, harnesses),
    prices: pricesError(form.inputPrice, form.outputPrice),
  };

  const save = useMutation({
    mutationFn: () =>
      model
        ? api.updateModel(model.id, modelChanges(model, form))
        : api.createModel(modelCreation(form)),
    onSuccess: () => {
      invalidateModelQueries(queryClient);
      onClose();
    },
    // The form shows the failure next to the field it is about.
    onError: () => setImpact(null),
  });
  // Asked at submit time, never from `usage_count`: the list may be behind, and without the impact nothing is saved.
  const checkUsage = useMutation({
    mutationFn: (id: string) => api.getModelUsage(id),
    onSuccess: (usages) => (usages.length > 0 ? setImpact(usages) : save.mutate()),
  });
  const busy = save.isPending || checkUsage.isPending;
  const serverErrors = save.error ? modelWriteErrors(save.error) : {};
  const titleMessage = (touched && localErrors.title) || serverErrors.title;
  const identifierMessage = (touched && localErrors.identifier) || serverErrors.identifier;
  const profileMessage = (touched && localErrors.providerProfile) || serverErrors.providerProfile;
  const pricesMessage = (touched && localErrors.prices) || serverErrors.prices;
  // The saved profile stays selectable by name while the list loads, or if it is gone from it.
  const profileOptions = compatibleProfiles(profiles.data ?? [], form.harness, harnesses);
  const savedProfile = model?.provider_profile_id;
  const savedMissing = savedProfile && !profileOptions.some((profile) => profile.id === savedProfile);

  const edit =
    (field: 'title' | 'identifier' | 'inputPrice' | 'outputPrice') => (e: ChangeEvent<HTMLInputElement>) => {
      // What is being checked or saved must stay what the form shows.
      if (busy) return;
      setForm((current) => ({ ...current, [field]: e.target.value }));
      save.reset();
      checkUsage.reset();
    };

  const submit = (e: FormEvent) => {
    e.preventDefault();
    setTouched(true);
    if (
      unchanged ||
      localErrors.title ||
      localErrors.identifier ||
      localErrors.providerProfile ||
      localErrors.prices ||
      busy
    ) {
      return;
    }
    if (model && needsImpact) checkUsage.mutate(model.id);
    else save.mutate();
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
        <Muted>Qualquer identificador de texto livre é aceito, por exemplo openai/gpt-5.</Muted>
        <Label>
          Tipo de execução
          <Select
            value={form.harness}
            disabled={model !== null}
            onChange={(e) => {
              if (busy || model !== null) return;
              const nextHarness = e.target.value as ModelHarness;
              const nextInfo = getHarnessInfo(nextHarness, harnesses);
              setForm((current) => {
                if (nextInfo?.profile_policy === 'none') {
                  return {
                    ...current,
                    harness: nextHarness,
                    providerProfileId: '',
                    instructorMode: nextInfo.supports_structured_output ? current.instructorMode : 'auto',
                  };
                }
                const allowed = compatibleProfiles(profiles.data ?? [], nextHarness, harnesses);
                const keepProfile =
                  !current.providerProfileId || allowed.some((p) => p.id === current.providerProfileId);
                return {
                  ...current,
                  harness: nextHarness,
                  providerProfileId: keepProfile ? current.providerProfileId : '',
                  instructorMode:
                    nextInfo && !nextInfo.supports_structured_output ? 'auto' : current.instructorMode,
                };
              });
              save.reset();
              checkUsage.reset();
            }}
          >
            {harnessSelectOptions.map((option) => (
              <option key={option.value} value={option.value}>
                {option.label}
              </option>
            ))}
          </Select>
        </Label>
        <Muted>
          {model
            ? 'O tipo de execução é fixado na criação e não pode ser alterado.'
            : (selectedHarness?.description ?? '')}
        </Muted>
        {profilePolicy === 'none' ? (
          <Label as="div">
            Perfil de provedor
            <Muted>Este harness usa exclusivamente o login local da CLI.</Muted>
          </Label>
        ) : (
          <Label>
            Perfil de provedor
            <Select
              value={form.providerProfileId}
              onChange={(e) => {
                if (busy) return;
                setForm((current) => ({ ...current, providerProfileId: e.target.value }));
                save.reset();
                checkUsage.reset();
              }}
              aria-invalid={profileMessage ? true : undefined}
              aria-describedby={profileMessage ? profileErrorId : undefined}
            >
              {profilePolicy === 'optional' ? (
                <option value="">Nenhum (login do próprio CLI)</option>
              ) : (
                <option value="" disabled>
                  Selecione um perfil de provedor
                </option>
              )}
              {savedMissing && <option value={savedProfile}>{model?.provider_profile_name ?? savedProfile}</option>}
              {profileOptions.map((profile) => (
                <option key={profile.id} value={profile.id}>
                  {profile.name}
                </option>
              ))}
            </Select>
          </Label>
        )}
        {profileMessage && <ErrorText id={profileErrorId}>{profileMessage}</ErrorText>}
        {profilePolicy !== 'none' && profiles.isError && (
          <ErrorText role="alert">Não foi possível carregar os perfis de provedor.</ErrorText>
        )}
        {showStructuredMode && (
          <Label>
            Modo de extração estruturada
            <Select
              value={form.instructorMode}
              onChange={(e) => {
                if (busy) return;
                setForm((current) => ({ ...current, instructorMode: e.target.value as InstructorMode }));
                save.reset();
                checkUsage.reset();
              }}
            >
              {INSTRUCTOR_MODE_OPTIONS.map((option) => (
                <option key={option.value} value={option.value}>
                  {option.label}
                </option>
              ))}
            </Select>
          </Label>
        )}
        <PriceRow>
          <Label>
            Preço de entrada (USD por 1M de tokens)
            <Input
              value={form.inputPrice}
              onChange={edit('inputPrice')}
              inputMode="decimal"
              placeholder="3"
              aria-invalid={pricesMessage ? true : undefined}
              aria-describedby={pricesMessage ? pricesErrorId : undefined}
            />
          </Label>
          <Label>
            Preço de saída (USD por 1M de tokens)
            <Input
              value={form.outputPrice}
              onChange={edit('outputPrice')}
              inputMode="decimal"
              placeholder="15"
              aria-invalid={pricesMessage ? true : undefined}
              aria-describedby={pricesMessage ? pricesErrorId : undefined}
            />
          </Label>
        </PriceRow>
        {pricesMessage && <ErrorText id={pricesErrorId}>{pricesMessage}</ErrorText>}
        <ToolUseWarning />
        {serverErrors.general && <ErrorText role="alert">{serverErrors.general}</ErrorText>}
        {checkUsage.error && (
          <ErrorText role="alert">
            Não foi possível consultar os agentes afetados, e nada foi salvo: {errorMessage(checkUsage.error)}
          </ErrorText>
        )}
        <Row $justify="flex-end">
          <Button type="button" onClick={onClose}>
            Cancelar
          </Button>
          <Button $variant="primary" type="submit" disabled={unchanged || busy}>
            Salvar
          </Button>
        </Row>
      </form>
      {model && impact && (
        <ModelImpactDialog
          title={model.title}
          identifier={identifierChanged ? form.identifier.trim() : null}
          usages={impact}
          pending={save.isPending}
          onConfirm={() => save.mutate()}
          onCancel={() => {
            if (!save.isPending) setImpact(null);
          }}
        />
      )}
    </Modal>
  );
}
