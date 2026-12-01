import { useMutation, useQueryClient } from '@tanstack/react-query';
import { AxiosError } from 'axios';
import { FlaskConical, RotateCcw, Save } from 'lucide-react';
import { useId, useState, type FormEvent } from 'react';
import styled from 'styled-components';
import { useHarnesses, useModels } from '../../hooks/useModels';
import { usePermissions } from '../../hooks/usePermissions';
import { queryKeys } from '../../hooks/useWebSocket';
import { api, errorMessage, type ApiErrorBody } from '../../services/api';
import { Modal } from '../layout/Modal';
import { Button, ErrorText, Input, Label, Muted, Panel, Row } from '../../styles/ui';
import { DEFAULT_COLUMN_LABELS, type AdvanceableColumn, type AppSettings } from '../../types/api';
import { formatStructuredOutputProbe, supportsStructuredOutput } from './modelRules';

const NAME_MAX = 60;
const ADVANCEABLE_COLUMNS: AdvanceableColumn[] = ['backlog', 'todo', 'doing', 'review', 'staging'];

type Field = 'instance_name' | 'new_project_auto_advance' | 'structured_output_model_id';

const Form = styled.form`
  display: flex;
  flex-direction: column;
  gap: ${({ theme }) => theme.space(4)};
  max-width: 640px;
`;

const Section = styled.section`
  display: flex;
  flex-direction: column;
  gap: ${({ theme }) => theme.space(2)};
  h2 { margin: 0; font-size: 16px; }
`;

const Switches = styled.div`
  display: flex;
  flex-wrap: wrap;
  gap: ${({ theme }) => theme.space(3)};
`;

const Switch = styled.label`
  display: inline-flex;
  align-items: center;
  gap: 6px;
  font-size: 13px;
`;

const SelectRow = styled.div`
  display: flex;
  align-items: center;
  gap: ${({ theme }) => theme.space(2)};
  flex-wrap: wrap;
`;

const Select = styled.select`
  flex: 1;
  min-width: 240px;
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

const ProbeSuccess = styled.p`
  margin: 0;
  font-size: 12px;
  color: ${({ theme }) => theme.colors.success};
`;

const Footer = styled(Row)`
  justify-content: space-between;
`;

function nameError(name: string): string | null {
  if (!name) return 'Informe o nome da instância.';
  if (name.length > NAME_MAX) return `Use no máximo ${NAME_MAX} caracteres.`;
  return null;
}

/** Messages of a 422 keyed by the body field in their `loc`; null when the error is not a 422. */
function fieldErrorsOf(error: unknown): Partial<Record<Field, string>> | null {
  if (!(error instanceof AxiosError) || error.response?.status !== 422) return null;
  const detail = (error.response.data as ApiErrorBody | undefined)?.detail;
  if (!Array.isArray(detail)) return null;
  const errors: Partial<Record<Field, string>> = {};
  for (const item of detail as { loc?: unknown[]; msg: string }[]) {
    const field = item.loc?.[1];
    if (
      field === 'instance_name' ||
      field === 'new_project_auto_advance' ||
      field === 'structured_output_model_id'
    ) {
      errors[field] ??= item.msg;
    }
  }
  return Object.keys(errors).length ? errors : null;
}

interface Props {
  settings: AppSettings;
}

/** Edits the instance-wide settings. Initialised once from `settings`; saving re-initialises it with the response. */
export function GlobalSettingsForm({ settings }: Props) {
  const queryClient = useQueryClient();
  const canEdit = usePermissions().can('settings.manage');
  const modelsQuery = useModels();
  const harnesses = useHarnesses().data;
  const instanceHeadingId = useId();
  const projectsHeadingId = useId();
  const structuredHeadingId = useId();
  const structuredSelectId = useId();
  const structuredErrorId = useId();
  const helpId = useId();
  const nameErrorId = useId();
  const columnsErrorId = useId();
  const [saved, setSaved] = useState(settings);
  const [instanceName, setInstanceName] = useState(settings.instance_name);
  const [autoAdvance, setAutoAdvance] = useState(settings.new_project_auto_advance);
  const [structuredModelId, setStructuredModelId] = useState(settings.structured_output_model_id ?? '');
  const [touched, setTouched] = useState(false);
  const [serverErrors, setServerErrors] = useState<Partial<Record<Field, string>>>({});
  const [notice, setNotice] = useState<string | null>(null);
  const [confirmingReset, setConfirmingReset] = useState(false);

  const normalizedName = instanceName.trim();
  const localError = nameError(normalizedName);
  const dirty =
    normalizedName !== saved.instance_name ||
    ADVANCEABLE_COLUMNS.some((c) => autoAdvance[c] !== saved.new_project_auto_advance[c]) ||
    structuredModelId !== (saved.structured_output_model_id ?? '');

  const testProbe = useMutation({
    mutationFn: (modelId: string) => api.testStructuredOutput(modelId),
  });

  const apply = (values: AppSettings, message: string) => {
    queryClient.setQueryData(queryKeys.appSettings, values);
    setSaved(values);
    setInstanceName(values.instance_name);
    setAutoAdvance(values.new_project_auto_advance);
    setStructuredModelId(values.structured_output_model_id ?? '');
    setTouched(false);
    setServerErrors({});
    setNotice(message);
  };

  const save = useMutation({
    mutationFn: () =>
      api.updateSettings({
        instance_name: normalizedName,
        new_project_auto_advance: autoAdvance,
        structured_output_model_id: structuredModelId || null,
      }),
    onSuccess: (values) => apply(values, 'Alterações salvas'),
    onError: (error) => setServerErrors(fieldErrorsOf(error) ?? {}),
  });

  const restore = useMutation({
    mutationFn: api.resetSettings,
    onSuccess: (values) => {
      testProbe.reset();
      apply(values, 'Padrões restaurados');
    },
  });
  const busy = save.isPending || restore.isPending;

  const edited = () => {
    setNotice(null);
    setServerErrors({});
    save.reset();
    restore.reset();
  };

  const submit = (e: FormEvent) => {
    e.preventDefault();
    setTouched(true);
    if (canEdit && dirty && !localError && !busy) save.mutate();
  };

  const discard = () => {
    setInstanceName(saved.instance_name);
    setAutoAdvance(saved.new_project_auto_advance);
    setStructuredModelId(saved.structured_output_model_id ?? '');
    setTouched(false);
    testProbe.reset();
    edited();
  };

  const eligibleModels = (modelsQuery.data ?? []).filter(
    (m) => supportsStructuredOutput(m.harness, harnesses) && m.provider_profile_id !== null,
  );
  const fallbackRef = saved.structured_output_model;
  const fallbackMissing =
    fallbackRef && !eligibleModels.some((m) => m.id === fallbackRef.id) ? fallbackRef : null;

  const nameMessage = (touched && localError) || serverErrors.instance_name;
  const columnsMessage = serverErrors.new_project_auto_advance;
  const structuredMessage = serverErrors.structured_output_model_id;
  // A 422 is shown next to its field; anything else as a general alert.
  const generalError =
    (save.error && !fieldErrorsOf(save.error) ? errorMessage(save.error) : null) ??
    (restore.error ? errorMessage(restore.error) : null);

  return (
    <Panel>
      <Form onSubmit={submit} noValidate>
        {!canEdit && <Muted>Somente administradores podem alterar as configurações globais.</Muted>}
        <Section aria-labelledby={instanceHeadingId}>
          <h2 id={instanceHeadingId}>Instância</h2>
          <Label>
            Nome da instância
            <Input
              value={instanceName}
              maxLength={NAME_MAX}
              readOnly={!canEdit}
              aria-readonly={canEdit ? undefined : true}
              aria-invalid={nameMessage ? true : undefined}
              aria-describedby={nameMessage ? `${helpId} ${nameErrorId}` : helpId}
              onChange={(e) => {
                setInstanceName(e.target.value);
                setTouched(true);
                edited();
              }}
            />
          </Label>
          <Muted id={helpId}>Exibido na barra superior e no título das abas.</Muted>
          {nameMessage && <ErrorText id={nameErrorId}>{nameMessage}</ErrorText>}
        </Section>
        <Section aria-labelledby={projectsHeadingId}>
          <h2 id={projectsHeadingId}>Novos projetos</h2>
          <Muted>
            Avanço automático padrão das colunas. Vale só para projetos criados depois; projetos existentes não mudam.
          </Muted>
          <Switches aria-describedby={columnsMessage ? columnsErrorId : undefined}>
            {ADVANCEABLE_COLUMNS.map((column) => (
              <Switch key={column}>
                <input
                  type="checkbox"
                  role="switch"
                  checked={autoAdvance[column]}
                  disabled={!canEdit}
                  onChange={(e) => {
                    setAutoAdvance((current) => ({ ...current, [column]: e.target.checked }));
                    edited();
                  }}
                />
                {DEFAULT_COLUMN_LABELS[column]}
              </Switch>
            ))}
          </Switches>
          {columnsMessage && <ErrorText id={columnsErrorId}>{columnsMessage}</ErrorText>}
        </Section>
        <Section aria-labelledby={structuredHeadingId}>
          <h2 id={structuredHeadingId}>Saídas estruturadas</h2>
          <Muted>
            Modelo usado pela plataforma para recuperar handoffs e envelopes malformados. Sem modelo padrão, a
            plataforma usa o modelo do próprio agente quando ele possuir perfil de provedor.
          </Muted>
          <Label htmlFor={structuredSelectId}>Modelo padrão de normalização</Label>
          <SelectRow>
            <Select
              id={structuredSelectId}
              value={structuredModelId}
              disabled={!canEdit}
              aria-invalid={structuredMessage ? true : undefined}
              aria-describedby={structuredMessage ? structuredErrorId : undefined}
              onChange={(e) => {
                setStructuredModelId(e.target.value);
                testProbe.reset();
                edited();
              }}
            >
              <option value="">Sem modelo padrão (usar o modelo do próprio agente quando tiver perfil)</option>
              {fallbackMissing && (
                <option value={fallbackMissing.id}>
                  {fallbackMissing.title} ({fallbackMissing.identifier})
                </option>
              )}
              {eligibleModels.map((model) => (
                <option key={model.id} value={model.id}>
                  {model.title} ({model.identifier})
                </option>
              ))}
            </Select>
            {canEdit && (
              <Button
                type="button"
                disabled={!structuredModelId || testProbe.isPending || busy}
                onClick={() => testProbe.mutate(structuredModelId)}
              >
                <FlaskConical size={14} /> Testar extração estruturada
              </Button>
            )}
          </SelectRow>
          {testProbe.isPending && <Muted>Testando extração estruturada…</Muted>}
          {!testProbe.isPending && testProbe.data?.ok && (
            <ProbeSuccess data-testid="structured-output-test-result">
              {formatStructuredOutputProbe(testProbe.data)}
            </ProbeSuccess>
          )}
          {!testProbe.isPending && testProbe.data && !testProbe.data.ok && (
            <ErrorText role="alert">{formatStructuredOutputProbe(testProbe.data)}</ErrorText>
          )}
          {!testProbe.isPending && testProbe.error && (
            <ErrorText role="alert">✖ {errorMessage(testProbe.error)}</ErrorText>
          )}
          {structuredMessage && <ErrorText id={structuredErrorId}>{structuredMessage}</ErrorText>}
        </Section>
        {canEdit && (
          <Footer>
            <Button type="button" disabled={busy} onClick={() => setConfirmingReset(true)}>
              <RotateCcw size={14} /> Restaurar padrões
            </Button>
            <Row>
              <Button type="button" $variant="ghost" disabled={!dirty || busy} onClick={discard}>
                Descartar alterações
              </Button>
              <Button type="submit" $variant="primary" disabled={!dirty || busy}>
                <Save size={14} /> Salvar
              </Button>
            </Row>
          </Footer>
        )}
        <Muted role="status">{notice ?? ''}</Muted>
        {generalError && <ErrorText role="alert">{generalError}</ErrorText>}
      </Form>
      {confirmingReset && (
        <Modal title="Restaurar padrões" onClose={() => setConfirmingReset(false)}>
          <Muted>
            O nome da instância volta a seguir a variável AGENTIC_APP_NAME, o avanço automático padrão de todas as
            colunas é desligado e o modelo padrão de normalização é limpo. Projetos existentes não mudam.
          </Muted>
          <Row $justify="flex-end">
            <Button type="button" onClick={() => setConfirmingReset(false)}>
              Cancelar
            </Button>
            <Button
              type="button"
              $variant="primary"
              onClick={() => {
                setConfirmingReset(false);
                edited();
                restore.mutate();
              }}
            >
              Confirmar
            </Button>
          </Row>
        </Modal>
      )}
    </Panel>
  );
}
