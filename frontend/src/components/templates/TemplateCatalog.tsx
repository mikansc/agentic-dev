import type { RepoTemplate } from '../../types/api';
import { Badge, Listbox, Muted, Row, Text, type ListboxItem } from '../ui';

/** Name of the protected built-in template seeded by the backend (D1, D12). */
export const BLANK_TEMPLATE_NAME = 'em branco';

/**
 * The blank template is the built-in one whose normalized name is "em branco";
 * a future built-in with another purpose must not be treated as blank (D12).
 */
export function isBlankTemplate(template: RepoTemplate): boolean {
  return template.is_builtin && template.name.trim().toLocaleLowerCase('pt-BR') === BLANK_TEMPLATE_NAME;
}

/** Default selection: the blank template when present, otherwise the first template of the catalog. */
export function defaultTemplate(templates: RepoTemplate[]): RepoTemplate | undefined {
  return templates.find(isBlankTemplate) ?? templates[0];
}

interface Props {
  templates: RepoTemplate[];
  selectedId: string | null;
  onSelect: (templateId: string) => void;
}

/** Catalog of repository templates, with the blank template highlighted as the default (D12). */
export function TemplateCatalog({ templates, selectedId, onSelect }: Props) {
  const options: ListboxItem[] = templates.map((template) => {
    const blank = isBlankTemplate(template);
    return {
      value: template.id,
      content: (
        <>
          <Row $gap={2}>
            <Text as="strong" $size="base" $weight={600}>
              {template.name}
            </Text>
            {blank && (
              <Badge $tone="primary" $size="sm">
                Padrão
              </Badge>
            )}
          </Row>
          {template.description && <Muted>{template.description}</Muted>}
        </>
      ),
    };
  });

  return (
    <Listbox
      $gap={2}
      aria-label="Templates de repositório"
      options={options}
      value={selectedId}
      onChange={onSelect}
    />
  );
}
