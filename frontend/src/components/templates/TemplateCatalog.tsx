import type { RepoTemplate } from '../../types/api';
import { useRovingTabIndex } from '../../hooks/useRovingTabIndex';
import { Badge, ChoiceCard, Muted, PlainList, Row, Stack, Text } from '../ui';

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
  const selectedIndex = templates.findIndex((template) => template.id === selectedId);
  const roving = useRovingTabIndex({
    count: templates.length,
    selectedIndex,
    onSelect: (index) => {
      const template = templates[index];
      if (template) onSelect(template.id);
    },
  });

  return (
    <Stack $gap={2}>
      <PlainList $gap={2} role="listbox" aria-label="Templates de repositório">
        {templates.map((template, index) => {
          const selected = template.id === selectedId;
          const blank = isBlankTemplate(template);
          return (
            <li key={template.id} role="presentation">
              <ChoiceCard
                ref={roving.setItemRef(index)}
                type="button"
                role="option"
                aria-selected={selected}
                tabIndex={roving.getTabIndex(index)}
                $selected={selected}
                onClick={() => onSelect(template.id)}
                onKeyDown={(event) => roving.handleKeyDown(event, index)}
              >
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
              </ChoiceCard>
            </li>
          );
        })}
      </PlainList>
    </Stack>
  );
}
