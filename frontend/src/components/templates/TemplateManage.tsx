import { useState } from 'react';
import { useCreateRepoTemplate, useDeleteRepoTemplate, useUpdateRepoTemplate } from '../../hooks/useRepoTemplates';
import { errorCode, errorMessage } from '../../services/api';
import type { RepoTemplate } from '../../types/api';
import {
  Badge,
  Button,
  ConfirmDialog,
  EmptyState,
  InsetCard,
  Muted,
  PlainList,
  Row,
  SectionHeader,
  Stack,
  Text,
  useToast,
} from '../ui';
import { TemplateEditor } from './TemplateEditor';
import { draftToCreatePayload, draftToUpdatePayload, type TemplateDraft } from './templateDraft';

interface Props {
  templates: RepoTemplate[];
}

/** Which editor is open: none, the create form or one existing template. */
type EditorState = { kind: 'create' } | { kind: 'edit'; template: RepoTemplate } | null;

/** The "Gerenciar templates" tab: list, create, edit and delete (RF-03, US-04, D12, D16). */
export function TemplateManage({ templates }: Props) {
  const create = useCreateRepoTemplate();
  const update = useUpdateRepoTemplate();
  const remove = useDeleteRepoTemplate();
  const { showToast } = useToast();
  const [editor, setEditor] = useState<EditorState>(null);
  const [pendingDelete, setPendingDelete] = useState<RepoTemplate | null>(null);
  const [deleteError, setDeleteError] = useState<string | null>(null);

  function openCreate() {
    create.reset();
    update.reset();
    setEditor({ kind: 'create' });
  }

  function openEdit(template: RepoTemplate) {
    create.reset();
    update.reset();
    setEditor({ kind: 'edit', template });
  }

  function closeEditor() {
    setEditor(null);
    create.reset();
    update.reset();
  }

  function save(draft: TemplateDraft) {
    if (!editor) return;
    if (editor.kind === 'create') {
      create.mutate(draftToCreatePayload(draft), {
        onSuccess: () => {
          setEditor(null);
          showToast({ message: 'Template criado.' });
        },
      });
      return;
    }
    update.mutate(
      { id: editor.template.id, body: draftToUpdatePayload(draft, editor.template) },
      {
        onSuccess: () => {
          setEditor(null);
          showToast({ message: 'Template atualizado.' });
        },
      },
    );
  }

  function askDelete(template: RepoTemplate) {
    setDeleteError(null);
    remove.reset();
    setPendingDelete(template);
  }

  function cancelDelete() {
    setPendingDelete(null);
    setDeleteError(null);
    remove.reset();
  }

  function confirmDelete() {
    if (!pendingDelete) return;
    setDeleteError(null);
    remove.mutate(pendingDelete.id, {
      onSuccess: () => {
        setPendingDelete(null);
        showToast({ message: 'Template excluído.' });
      },
      onError: (error) => {
        if (errorCode(error) === 'template_protected') {
          setDeleteError('Template embutido protegido: ele não pode ser excluído.');
        } else {
          setDeleteError(errorMessage(error));
        }
      },
    });
  }

  if (editor) {
    const creating = editor.kind === 'create';
    return (
      <InsetCard $padding={4} $gap={4}>
        <TemplateEditor
          key={creating ? 'new-template' : editor.template.id}
          template={creating ? null : editor.template}
          saving={creating ? create.isPending : update.isPending}
          error={creating ? create.error : update.error}
          onSave={save}
          onCancel={closeEditor}
        />
      </InsetCard>
    );
  }

  return (
    <Stack $gap={4}>
      <SectionHeader
        title="Templates cadastrados"
        description="Templates globais ficam disponíveis para todos os projetos da instância."
        actions={
          <Button type="button" $variant="primary" onClick={openCreate}>
            Novo template
          </Button>
        }
      />
      {templates.length === 0 ? (
        <EmptyState
          title="Nenhum template cadastrado."
          description="Crie o primeiro template para disponibilizá-lo na aba de criação de projetos."
        />
      ) : (
        <PlainList $gap={2} aria-label="Templates cadastrados">
          {templates.map((template) => (
            <li key={template.id}>
              <InsetCard $gap={2}>
                <Row $justify="space-between" $align="flex-start" $gap={3}>
                  <Stack $gap={1} $flex={1}>
                    <Row $gap={2}>
                      <Text as="strong" $size="base" $weight={600}>
                        {template.name}
                      </Text>
                      {template.is_builtin && (
                        <Badge $tone="primary" $size="sm">
                          Embutido
                        </Badge>
                      )}
                    </Row>
                    <Muted>{template.description || 'Sem descrição.'}</Muted>
                  </Stack>
                  <Row $gap={2}>
                    <Button type="button" $size="sm" onClick={() => openEdit(template)}>
                      Editar
                    </Button>
                    <Button
                      type="button"
                      $size="sm"
                      $variant="danger"
                      disabled={template.is_builtin}
                      aria-label={`Excluir ${template.name}`}
                      onClick={() => askDelete(template)}
                    >
                      Excluir
                    </Button>
                  </Row>
                </Row>
                {template.is_builtin && (
                  <Muted>Template embutido protegido: o nome e a exclusão são bloqueados.</Muted>
                )}
              </InsetCard>
            </li>
          ))}
        </PlainList>
      )}
      {pendingDelete && (
        <ConfirmDialog
          title="Excluir template"
          message={`Excluir o template "${pendingDelete.name}"? Esta ação não pode ser desfeita.`}
          confirmLabel="Excluir"
          danger
          pending={remove.isPending}
          error={deleteError}
          onConfirm={confirmDelete}
          onCancel={cancelDelete}
        />
      )}
    </Stack>
  );
}
