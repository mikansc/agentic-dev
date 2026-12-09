import { Link } from 'react-router';
import styled from 'styled-components';
import { projectPath, SECTION_LABELS, type Section } from '../../routes/paths';
import type { Project } from '../../types/api';

const Bar = styled.nav`
  display: flex;
  align-items: baseline;
  flex-wrap: wrap;
  gap: ${({ theme }) => theme.space(2)};
  min-width: 0;
`;

const ProjectLink = styled(Link)`
  font-size: ${({ theme }) => theme.fontSize.base};
  font-weight: 500;
  color: ${({ theme }) => theme.colors.textMuted};
  text-decoration: none;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  &:hover { color: ${({ theme }) => theme.colors.text}; }
`;

const Separator = styled.span`
  color: ${({ theme }) => theme.colors.textMuted};
`;

/** The current section is the page's h1: one location indicator, the project name appearing once. */
const Current = styled.h1`
  margin: 0;
  font-size: 20px;
  font-weight: 700;
  color: ${({ theme }) => theme.colors.text};
`;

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
    <Bar aria-label="Localização">
      <ProjectLink to={projectPath(project.id)}>{project.name}</ProjectLink>
      <Separator aria-hidden>›</Separator>
      {epic && (
        <>
          <ProjectLink to={projectPath(project.id, 'epics')}>{SECTION_LABELS.epics}</ProjectLink>
          <Separator aria-hidden>›</Separator>
        </>
      )}
      <Current aria-current="page">{current}</Current>
    </Bar>
  );
}
