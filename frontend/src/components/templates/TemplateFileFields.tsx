import { Button, ErrorText, Input, Label, Muted, Stack, Text, TextArea } from '../ui';
import type { TemplateErrors, TemplateFileDraft } from './templateDraft';

interface Props {
  files: TemplateFileDraft[];
  errors: TemplateErrors;
  onChange: (index: number, patch: Partial<TemplateFileDraft>) => void;
  onRemove: (index: number) => void;
  onAdd: () => void;
}

/** Files written into the repository by the template, each path and content edited as text (D1, D6). */
export function TemplateFileFields({ files, errors, onChange, onRemove, onAdd }: Props) {
  return (
    <Stack $gap={3}>
      {files.length === 0 && (
        <Muted>Nenhum arquivo declarado. O repositório será criado sem arquivos adicionais do template.</Muted>
      )}
      {files.map((file, index) => {
        const id = `template-file-${index}`;
        const pathError = errors[`file.${index}.path`];
        return (
          <Stack key={file.key} $gap={2} role="group" aria-label={`Arquivo ${index + 1}`}>
            <Text as="strong" $size="base" $weight={600}>
              Arquivo {index + 1}
            </Text>
            <Stack $gap={1}>
              <Label htmlFor={`${id}-path`}>Caminho do arquivo *</Label>
              <Input
                id={`${id}-path`}
                value={file.path}
                placeholder="src/{{service}}/README.md"
                onChange={(event) => onChange(index, { path: event.target.value })}
              />
              {pathError && <ErrorText role="alert">{pathError}</ErrorText>}
            </Stack>
            <Stack $gap={1}>
              <Label htmlFor={`${id}-content`}>Conteúdo do arquivo</Label>
              <TextArea
                id={`${id}-content`}
                rows={8}
                value={file.content}
                onChange={(event) => onChange(index, { content: event.target.value })}
              />
            </Stack>
            <Stack $gap={2} $align="flex-start">
              <Button
                type="button"
                $size="sm"
                $variant="ghost"
                aria-label={`Remover arquivo ${index + 1}`}
                onClick={() => onRemove(index)}
              >
                Remover
              </Button>
            </Stack>
          </Stack>
        );
      })}
      <Stack $gap={2} $align="flex-start">
        <Button type="button" onClick={onAdd}>
          Adicionar arquivo
        </Button>
      </Stack>
    </Stack>
  );
}
