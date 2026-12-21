import styled from 'styled-components';
import type { TechDecisionVersion } from '../../types/api';
import { lineDiff } from '../../utils/lineDiff';
import { CodeBlock, Text } from '../ui';
import { formatDecisionRepositories } from './RepositoryChips';

const Line = styled(Text)<{ $type: 'same' | 'add' | 'del' }>`
  display: block;
  white-space: pre-wrap;
  font-size: inherit;
  color: ${({ $type, theme }) =>
    $type === 'add' ? theme.colors.success : $type === 'del' ? theme.colors.danger : theme.colors.textMuted};
`;

const SIGN = { same: ' ', add: '+', del: '-' } as const;

/** A version as plain text, so its fields can be compared line by line. */
export function versionText(v: TechDecisionVersion): string {
  const refs = v.cross_cutting ? 'Transversal' : v.requirement_refs.join(', ');
  const repos = formatDecisionRepositories(v.repositories);
  return [
    `# ${v.title}`,
    `Requisitos: ${refs}`,
    `Repositórios: ${repos}`,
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
    <CodeBlock $wrap aria-label={`Diferenças entre v${previous.version} e v${current.version}`}>
      {lines.map((line, i) => (
        <Line key={i} $type={line.type} data-diff={line.type}>
          {SIGN[line.type]} {line.text}
        </Line>
      ))}
    </CodeBlock>
  );
}
