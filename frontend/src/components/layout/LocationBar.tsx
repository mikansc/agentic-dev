import { projectPath, SECTION_LABELS, type Section } from '../../routes/paths';
import type { Project } from '../../types/api';
import { PageTitle, Row, SmartLink, Text } from '../ui';

interface Props {
  project: Project;
  section: Section;
  /** When inside one epic, the trail ends on the epic's title instead of the section label. */
  epic?: { id: string; title: string };
}

/**
 * The single location indicator of a project page (feature 037, FR-008/FR-009): `Projeto › Seção [› Épico]`.
 * The project segment links to its default section; the current node carries `aria-current` through the h1.
 */
export function LocationBar({ project, section, epic }: Props) {
  const current = epic ? epic.title : SECTION_LABELS[section];
  return (
    <Row as="nav" aria-label="Localização" $align="baseline" $gap={2} $minWidth={0}>
      <Text as={SmartLink} to={projectPath(project.id)} $size="base" $weight={500} $tone="muted" $truncate>
        {project.name}
      </Text>
      <Text $tone="muted" aria-hidden>
        ›
      </Text>
      {epic && (
        <>
          <Text as={SmartLink} to={projectPath(project.id, 'epics')} $size="base" $weight={500} $tone="muted" $truncate>
            {SECTION_LABELS.epics}
          </Text>
          <Text $tone="muted" aria-hidden>
            ›
          </Text>
        </>
      )}
      <PageTitle aria-current="page">{current}</PageTitle>
    </Row>
  );
}
