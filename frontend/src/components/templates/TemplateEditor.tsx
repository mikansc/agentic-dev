import { useEffect, useState, type FormEvent } from 'react';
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
  TextArea,
} from '../ui';
import { TemplateFileFields } from './TemplateFileFields';
import { TemplateParameterFields } from './TemplateParameterFields';
import {
  blankFileDraft,
  blankParameterDraft,
  mapTemplateApiError,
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

/** Assisted editor for a template: metadata, parameters, files and project defaults (D6, D14). */
export function TemplateEditor({ template, saving = false, error, onSave, onCancel }: Props) {
  const [draft, setDraft] = useState<TemplateDraft>(() => templateToDraft(template));
  const [localErrors, setLocalErrors] = useState<TemplateErrors>({});
  const templateId = template?.id;

  useEffect(() => {
    setDraft(templateToDraft(template));
    setLocalErrors({});
  }, [templateId]);

  const backend = error ? mapTemplateApiError(error) : { errors: {}, general: null };
  const errors: TemplateErrors = { ...backend.errors, ...localErrors };

  function updateDraft(patch: Partial<TemplateDraft>) {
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
    setDraft((current) => ({
      ...current,
      parameters: current.parameters.map((parameter, position) =>
        position === index ? { ...parameter, ...patch } : parameter,
      ),
    }));
    clearErrors(
      (key) => key === 'parameters' || key === `param.${index}` || key.startsWith(`param.${index}.`),
    );
  }

  function addParameter() {
    updateDraft({ parameters: [...draft.parameters, blankParameterDraft()] });
    clearErrors((key) => key === 'parameters' || key.startsWith('param.'));
  }

  function removeParameter(index: number) {
    updateDraft({ parameters: draft.parameters.filter((_, position) => position !== index) });
    clearErrors((key) => key === 'parameters' || key.startsWith('param.'));
  }

  function changeFile(index: number, patch: Partial<TemplateFileDraft>) {
    setDraft((current) => ({
      ...current,
      files: current.files.map((file, position) => (position === index ? { ...file, ...patch } : file)),
    }));
    clearErrors((key) => key === 'files' || key === `file.${index}` || key.startsWith(`file.${index}.`));
  }

  function addFile() {
    updateDraft({ files: [...draft.files, blankFileDraft()] });
    clearErrors((key) => key === 'files' || key.startsWith('file.'));
  }

  function removeFile(index: number) {
    updateDraft({ files: draft.files.filter((_, position) => position !== index) });
    clearErrors((key) => key === 'files' || key.startsWith('file.'));
  }

  function submit(event: FormEvent) {
    event.preventDefault();
    const nextErrors = validateTemplateDraft(draft, template);
    setLocalErrors(nextErrors);
    if (Object.keys(nextErrors).length > 0) return;
    onSave(draft);
  }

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
      {backend.general && <ErrorText role="alert">{backend.general}</ErrorText>}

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
