import { useMutation, useQueryClient } from '@tanstack/react-query';
import { AxiosError } from 'axios';
import { RotateCcw, Save } from 'lucide-react';
import { useId, useState, type FormEvent } from 'react';
import styled from 'styled-components';
import { usePermissions } from '../../hooks/usePermissions';
import { queryKeys } from '../../hooks/useWebSocket';
import { api, errorMessage, type ApiErrorBody } from '../../services/api';
import { Modal } from '../layout/Modal';
import { Button, ErrorText, Input, Label, Muted, Panel, Row } from '../../styles/ui';
import { DEFAULT_COLUMN_LABELS, type AdvanceableColumn, type AppSettings } from '../../types/api';

const NAME_MAX = 60;
const ADVANCEABLE_COLUMNS: AdvanceableColumn[] = ['backlog', 'todo', 'doing', 'review', 'staging'];

type Field = 'instance_name' | 'new_project_auto_advance';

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
    if (field === 'instance_name' || field === 'new_project_auto_advance') errors[field] ??= item.msg;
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
  const instanceHeadingId = useId();
  const projectsHeadingId = useId();
  const helpId = useId();
  const nameErrorId = useId();
  const columnsErrorId = useId();
  const [saved, setSaved] = useState(settings);
  const [instanceName, setInstanceName] = useState(settings.instance_name);
  const [autoAdvance, setAutoAdvance] = useState(settings.new_project_auto_advance);
  const [touched, setTouched] = useState(false);
  const [serverErrors, setServerErrors] = useState<Partial<Record<Field, string>>>({});
  const [notice, setNotice] = useState<string | null>(null);
  const [confirmingReset, setConfirmingReset] = useState(false);

  const normalizedName = instanceName.trim();
  const localError = nameError(normalizedName);
  const dirty =
    normalizedName !== saved.instance_name ||
    ADVANCEABLE_COLUMNS.some((c) => autoAdvance[c] !== saved.new_project_auto_advance[c]);

  const apply = (values: AppSettings, message: string) => {
    queryClient.setQueryData(queryKeys.appSettings, values);
    setSaved(values);
    setInstanceName(values.instance_name);
    setAutoAdvance(values.new_project_auto_advance);
    setTouched(false);
    setServerErrors({});
    setNotice(message);
  };

  const save = useMutation({
    mutationFn: () => api.updateSettings({ instance_name: normalizedName, new_project_auto_advance: autoAdvance }),
    onSuccess: (values) => apply(values, 'Alterações salvas'),
    onError: (error) => setServerErrors(fieldErrorsOf(error) ?? {}),
  });

  const restore = useMutation({
    mutationFn: api.resetSettings,
    onSuccess: (values) => apply(values, 'Padrões restaurados'),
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
    setTouched(false);
    edited();
  };

  const nameMessage = (touched && localError) || serverErrors.instance_name;
  const columnsMessage = serverErrors.new_project_auto_advance;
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
            O nome da instância volta a seguir a variável AGENTIC_APP_NAME e o avanço automático padrão de todas as
            colunas é desligado. Projetos existentes não mudam.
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
