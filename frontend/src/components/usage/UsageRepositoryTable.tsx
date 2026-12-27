import { Badge, Muted, Panel, Row, Table, TableContainer, Td, Th } from '../../components/ui';
import type { UsageRepositoryRow } from '../../types/api';
import { formatTokens, formatUsd } from '../../utils/formatUsage';
import { EstimateHint } from './UsageCards';

export const PROJECT_LEVEL_LABEL = 'Nível do projeto (planejamento)';

export function UsageRepositoryTable({ rows }: { rows: UsageRepositoryRow[] }) {
  return (
    <Panel aria-label="Consumo por repositório">
      <TableContainer>
        <Table>
          <thead>
            <tr>
              <Th>Repositório</Th>
              <Th>Execuções</Th>
              <Th>
                Custo <EstimateHint />
              </Th>
              <Th>Tokens</Th>
            </tr>
          </thead>
          <tbody>
            {rows.map((row) => {
              const isProjectLevel = row.repository_id === null;
              const name = isProjectLevel ? PROJECT_LEVEL_LABEL : row.label ?? 'Repositório';
              return (
                <tr key={row.repository_id ?? 'project-level'}>
                  <Td>
                    <Row $gap={2} $align="center">
                      {isProjectLevel ? <Muted>{name}</Muted> : <span>{name}</span>}
                      {row.unlinked && <Badge>Desvinculado</Badge>}
                    </Row>
                  </Td>
                  <Td $align="right" $numeric>
                    {row.runs}
                    {row.no_data_runs > 0 && <Muted> ({row.no_data_runs} sem dados)</Muted>}
                  </Td>
                  <Td $align="right" $numeric>
                    {formatUsd(row.cost_usd)}
                  </Td>
                  <Td $align="right" $numeric>
                    {formatTokens(row.tokens.total)}
                  </Td>
                </tr>
              );
            })}
          </tbody>
        </Table>
      </TableContainer>
    </Panel>
  );
}
