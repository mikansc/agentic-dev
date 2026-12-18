import { useEffect, useEffectEvent, useId, useState, type FormEvent } from 'react';
import type { RepoTemplate } from '../../types/api';
import {
  Button,
  ErrorText,
  FormGrid,
  Input,
  Label,
  Notice,
  Row,
  SectionHeader,
  Stack,
  Tabs,
  TextArea,
} from '../ui';
import { TemplateFileFields } from './TemplateFileFields';
import { TemplateParameterFields } from './TemplateParameterFields';
import {
  blankFileDraft,
  blankParameterDraft,
  mapTemplateApiError,
  parseTemplateJson,
  payloadToDraft,
  serializeTemplateDraft,
  templateToDraft,
  validateTemplateDraft,
  type TemplateDraft,
  type TemplateErrors,
  type TemplateFileDraft,
  type TemplateParameterDraft,
} from './templateDraft';

interface Props {
  /** The template being edited; `null`/omitted opens the create form. */
  template?: RepoTemplate | null;
  saving?: boolean;
  error?: unknown;
  onSave: (draft: TemplateDraft) => void;
  onCancel: () => void;
}

/** Which half of the hybrid editor is visible (D6, D14). */
type EditorMode = 'visual' | 'json';

/** Assisted editor for a template: metadata, parameters, files and project defaults (D6, D14). */
export function TemplateEditor({ template, saving = false, error, onSave, onCancel }: Props) {
  const [draft, setDraft] = useState<TemplateDraft>(() => templateToDraft(template));
  const [localErrors, setLocalErrors] = useState<TemplateErrors>({});
  const [mode, setMode] = useState<EditorMode>('visual');
  const [jsonText, setJsonText] = useState('');
  const [jsonError, setJsonError] = useState<string | null>(null);
  const [backendDismissed, setBackendDismissed] = useState(false);
  const tabsPanelId = useId();

  // Reset only when the template identity/version changes, not on a new object reference.
  const resetKey = template ? `${template.id}:${template.updated_at}` : 'new';
  const resetDraft = useEffectEvent(() => {
    setDraft(templateToDraft(template));
    setLocalErrors({});
    setMode('visual');
    setJsonText('');
    setJsonError(null);
  });
  useEffect(() => {
    resetDraft();
  }, [resetKey]);

  const backend = error && !backendDismissed ? mapTemplateApiError(error) : { errors: {}, general: null };
  const errors: TemplateErrors = { ...backend.errors, ...localErrors };

  // A rejected write brings field errors; they only make sense in the assisted form (D15).
  // identity-dep-reset-exception: cada rejeição do backend é um evento novo, mesmo com payload igual.
  useEffect(() => {
    if (!error) return;
    if (Object.keys(mapTemplateApiError(error).errors).length > 0) setMode('visual');
  }, [error]);

  // A new rejected write is a fresh error: reveal it again even after a previous edit dismissed it.
  // identity-dep-reset-exception: um novo erro deve reabrir o aviso, mesmo com payload igual.
  useEffect(() => {
    setBackendDismissed(false);
  }, [error]);

  /** The first edit after a rejected write makes the server message stale. */
  function markEdited() {
    if (error) setBackendDismissed(true);
  }

  function updateDraft(patch: Partial<TemplateDraft>) {
    markEdited();
    setDraft((current) => ({ ...current, ...patch }));
  }

  function clearErrors(predicate: (key: string) => boolean) {
    setLocalErrors((current) => {
      const next: TemplateErrors = {};
      for (const [key, message] of Object.entries(current)) {
        if (!predicate(key)) next[key] = message;
      }
      return next;
    });
  }

  function changeParameter(index: number, patch: Partial<TemplateParameterDraft>) {
    markEdited();
    setDraft((current) => ({
      ...current,
      parameters: current.parameters.map((parameter, position) =>
        position === index ? { ...parameter, ...patch } : parameter,
      ),
    }));
    clearErrors((key) => key === 'parameters' || key === `param.${index}` || key.startsWith(`param.${index}.`));
  }

  function addParameter() {
    markEdited();
    setDraft((current) => ({ ...current, parameters: [...current.parameters, blankParameterDraft()] }));
    clearErrors((key) => key === 'parameters' || key.startsWith('param.'));
  }

  function removeParameter(index: number) {
    markEdited();
    setDraft((current) => ({
      ...current,
      parameters: current.parameters.filter((_, position) => position !== index),
    }));
    clearErrors((key) => key === 'parameters' || key.startsWith('param.'));
  }

  function changeFile(index: number, patch: Partial<TemplateFileDraft>) {
    markEdited();
    setDraft((current) => ({
      ...current,
      files: current.files.map((file, position) => (position === index ? { ...file, ...patch } : file)),
    }));
    clearErrors((key) => key === 'files' || key === `file.${index}` || key.startsWith(`file.${index}.`));
  }

  function addFile() {
    markEdited();
    setDraft((current) => ({ ...current, files: [...current.files, blankFileDraft()] }));
    clearErrors((key) => key === 'files' || key.startsWith('file.'));
  }

  function removeFile(index: number) {
    markEdited();
    setDraft((current) => ({ ...current, files: current.files.filter((_, position) => position !== index) }));
    clearErrors((key) => key === 'files' || key.startsWith('file.'));
  }

  /** Visual → JSON always re-serializes the form (source of truth); JSON → visual only with valid JSON. */
  function changeMode(next: string) {
    if (next !== 'visual' && next !== 'json') return;
    if (next === mode) return;
    if (next === 'json') {
      setJsonText(serializeTemplateDraft(draft));
      setJsonError(null);
      setMode('json');
      return;
    }
    const parsed = parseTemplateJson(jsonText);
    if (!parsed.ok) {
      setJsonError(parsed.error);
      return;
    }
    if (template?.is_builtin && parsed.payload.name !== template.name) {
      setJsonError('O nome do template embutido não pode ser alterado.');
      return;
    }
    const nextDraft = payloadToDraft(parsed.payload);
    setDraft(nextDraft);
    setJsonError(null);
    setLocalErrors(validateTemplateDraft(nextDraft, template));
    setMode('visual');
  }

  function changeJson(text: string) {
    markEdited();
    setJsonText(text);
    const parsed = parseTemplateJson(text);
    setJsonError(parsed.error ?? null);
  }

  function submit(event: FormEvent) {
    event.preventDefault();
    let nextDraft = draft;
    if (mode === 'json') {
      const parsed = parseTemplateJson(jsonText);
      if (!parsed.ok) {
        setJsonError(parsed.error);
        return;
      }
      if (template?.is_builtin && parsed.payload.name !== template.name) {
        setJsonError('O nome do template embutido não pode ser alterado.');
        return;
      }
      nextDraft = payloadToDraft(parsed.payload);
      setDraft(nextDraft);
      setJsonError(null);
    }
    const nextErrors = validateTemplateDraft(nextDraft, template);
    setLocalErrors(nextErrors);
    if (Object.keys(nextErrors).length > 0) {
      // The JSON is syntactically valid but breaks a form rule: reveal the fields that need fixing.
      if (mode === 'json') setMode('visual');
      return;
    }
    onSave(nextDraft);
  }

  const visualContent = (
    <Stack $gap={4}>
      <Stack $gap={2}>
        <Label htmlFor="template-editor-name">Nome do template *</Label>
        <Input
          id="template-editor-name"
          value={draft.name}
          disabled={template?.is_builtin}
          onChange={(event) => {
            updateDraft({ name: event.target.value });
            clearErrors((key) => key === 'name');
          }}
        />
        {errors.name && <ErrorText role="alert">{errors.name}</ErrorText>}
      </Stack>

      <Stack $gap={2}>
        <Label htmlFor="template-editor-description">Descrição do template</Label>
        <TextArea
          id="template-editor-description"
          $mono={false}
          rows={3}
          value={draft.description}
          onChange={(event) => {
            updateDraft({ description: event.target.value });
            clearErrors((key) => key === 'description');
          }}
        />
        {errors.description && <ErrorText role="alert">{errors.description}</ErrorText>}
      </Stack>

      <Stack $gap={2}>
        <SectionHeader
          level={3}
          title="Parâmetros"
          description="Variáveis declaradas pelo template. Use {{nome}} nos caminhos e no conteúdo dos arquivos."
        />
        {errors.parameters && <ErrorText role="alert">{errors.parameters}</ErrorText>}
        <TemplateParameterFields
          parameters={draft.parameters}
          errors={errors}
          onChange={changeParameter}
          onRemove={removeParameter}
          onAdd={addParameter}
        />
      </Stack>

      <Stack $gap={2}>
        <SectionHeader
          level={3}
          title="Arquivos"
          description="Caminhos relativos e conteúdo gravado no repositório ao instanciar o template."
        />
        {errors.files && <ErrorText role="alert">{errors.files}</ErrorText>}
        <TemplateFileFields
          files={draft.files}
          errors={errors}
          onChange={changeFile}
          onRemove={removeFile}
          onAdd={addFile}
        />
      </Stack>

      <Stack $gap={2}>
        <SectionHeader level={3} title="Padrões do projeto" />
        {errors.defaults && <ErrorText role="alert">{errors.defaults}</ErrorText>}
        <FormGrid>
          <Stack $gap={1}>
            <Label htmlFor="template-editor-branch">Branch padrão</Label>
            <Input
              id="template-editor-branch"
              value={draft.defaultBranch}
              onChange={(event) => {
                updateDraft({ defaultBranch: event.target.value });
                clearErrors((key) => key === 'defaultBranch');
              }}
            />
            {errors.defaultBranch && <ErrorText role="alert">{errors.defaultBranch}</ErrorText>}
          </Stack>
          <Stack $gap={1}>
            <Label htmlFor="template-editor-adr">Diretório de ADRs</Label>
            <Input
              id="template-editor-adr"
              value={draft.adrDir}
              onChange={(event) => {
                updateDraft({ adrDir: event.target.value });
                clearErrors((key) => key === 'adrDir');
              }}
            />
            {errors.adrDir && <ErrorText role="alert">{errors.adrDir}</ErrorText>}
          </Stack>
        </FormGrid>
        <Stack $gap={1}>
          <Label htmlFor="template-editor-setup">Comando de setup do worktree</Label>
          <Input
            id="template-editor-setup"
            value={draft.worktreeSetupCommand}
            placeholder="npm ci"
            onChange={(event) => {
              updateDraft({ worktreeSetupCommand: event.target.value });
              clearErrors((key) => key === 'worktreeSetupCommand');
            }}
          />
          {errors.worktreeSetupCommand && <ErrorText role="alert">{errors.worktreeSetupCommand}</ErrorText>}
        </Stack>
      </Stack>

      {errors.definition && <ErrorText role="alert">{errors.definition}</ErrorText>}
    </Stack>
  );

  const jsonContent = (
    <Stack $gap={2}>
      <Notice $tone="info" role="status">
        Edite o payload completo com name, description e definition. Campos gerenciados pelo servidor (id,
        is_builtin, created_at e updated_at) são descartados ao salvar.
      </Notice>
      {template?.is_builtin && (
        <Notice $tone="warning" role="status">
          O nome do template embutido é somente leitura: alterar name impede o salvamento.
        </Notice>
      )}
      <Label htmlFor="template-editor-json">JSON do template</Label>
      <TextArea
        id="template-editor-json"
        rows={24}
        spellCheck={false}
        value={jsonText}
        onChange={(event) => changeJson(event.target.value)}
      />
      {jsonError && <ErrorText role="alert">{jsonError}</ErrorText>}
      {Object.keys(backend.errors).length > 0 && (
        <ErrorText role="alert">O servidor recusou o template. Confira os campos no formulário.</ErrorText>
      )}
    </Stack>
  );

  return (
    <Stack as="form" $gap={4} onSubmit={submit}>
      <SectionHeader
        title={template ? `Editar ${template.name}` : 'Novo template'}
        description="O template define os arquivos iniciais do repositório e os campos exibidos ao criar um projeto."
      />
      {template?.is_builtin && (
        <Notice $tone="info" role="status">
          Template embutido: o nome não pode ser alterado e a exclusão fica desabilitada.
        </Notice>
      )}

      <Tabs
        label="Modo de edição"
        panelId={tabsPanelId}
        active={mode}
        onChange={changeMode}
        tabs={[
          { id: 'visual', label: 'Formulário', content: visualContent },
          { id: 'json', label: 'JSON', content: jsonContent },
        ]}
      />

      {backend.general && <ErrorText role="alert">{backend.general}</ErrorText>}
      {backend.errors.form && <ErrorText role="alert">{backend.errors.form}</ErrorText>}

      <Row $justify="flex-end">
        <Button type="button" onClick={onCancel} disabled={saving}>
          Cancelar
        </Button>
        <Button type="submit" $variant="primary" disabled={saving}>
          {saving ? 'Salvando…' : 'Salvar template'}
        </Button>
      </Row>
    </Stack>
  );
}
