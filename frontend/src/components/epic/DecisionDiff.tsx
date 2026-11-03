import styled from 'styled-components';
import type { TechDecisionVersion } from '../../types/api';
import { lineDiff } from '../../utils/lineDiff';

const Pre = styled.pre`
  margin: 0;
  padding: 8px 0;
  overflow-x: auto;
  font-family: ${({ theme }) => theme.font.mono};
  font-size: 12px;
  line-height: 1.5;
  border: 1px solid ${({ theme }) => theme.colors.border};
  border-radius: ${({ theme }) => theme.radii.sm};
`;

const Line = styled.span<{ $type: 'same' | 'add' | 'del' }>`
  display: block;
  padding: 0 10px;
  white-space: pre-wrap;
  color: ${({ $type, theme }) =>
    $type === 'add' ? theme.colors.success : $type === 'del' ? theme.colors.danger : theme.colors.textMuted};
`;

const SIGN = { same: ' ', add: '+', del: '-' } as const;

/** A version as plain text, so its fields can be compared line by line. */
export function versionText(v: TechDecisionVersion): string {
  const refs = v.cross_cutting ? 'Transversal' : v.requirement_refs.join(', ');
  return [
    `# ${v.title}`,
    `Requisitos: ${refs}`,
    '',
    v.description,
    '',
    '## Trade-offs',
    v.tradeoffs,
    '',
    '## Impactos',
    v.impacts,
  ].join('\n');
}

/** What changed from `previous` to `current`, line by line. */
export function DecisionDiff({ previous, current }: { previous: TechDecisionVersion; current: TechDecisionVersion }) {
  const lines = lineDiff(versionText(previous), versionText(current));
  return (
    <Pre aria-label={`Diferenças entre v${previous.version} e v${current.version}`}>
      {lines.map((line, i) => (
        <Line key={i} $type={line.type} data-diff={line.type}>
          {SIGN[line.type]} {line.text}
        </Line>
      ))}
    </Pre>
  );
}
