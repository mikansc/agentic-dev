import styled from 'styled-components';
import { Badge, InlineCode, Panel, ProgressBar, Table, TableContainer, Td, Th } from '../../components/ui';
import type { UsageModelRow } from '../../types/api';
import { formatTokens, formatUsd } from '../../utils/formatUsage';
import { CALCULATED_HINT, CALCULATED_LABEL, MIXED_HINT } from './labels';
import { EstimateHint } from './UsageCards';

const ShareBar = styled(ProgressBar)`
  width: 80px;
  margin-top: ${({ theme }) => theme.space(1)};
`;

export function UsageModelTable({ models }: { models: UsageModelRow[] }) {
  const max = Math.max(0, ...models.map((m) => m.cost_usd ?? 0));
  return (
    <Panel aria-label="Consumo por modelo">
      <TableContainer>
        <Table>
          <thead>
            <tr>
              <Th>Modelo</Th>
              <Th>
                Custo <EstimateHint />
              </Th>
              <Th>Tokens</Th>
            </tr>
          </thead>
          <tbody>
            {models.map((m) => {
              const ratio = max ? (m.cost_usd ?? 0) / max : 0;
              return (
                <tr key={m.model}>
                  <Td>
                    <InlineCode>{m.model}</InlineCode>
                  </Td>
                  <Td $align="right" $numeric>
                    {formatUsd(m.cost_usd)}
                    {(m.cost_source === 'calculated' || m.cost_source === 'mixed') && (
                      <Badge title={m.cost_source === 'mixed' ? MIXED_HINT : CALCULATED_HINT}>{CALCULATED_LABEL}</Badge>
                    )}
                    <ShareBar
                      data-testid="model-share"
                      data-ratio={ratio.toFixed(2)}
                      value={ratio * 100}
                      label={`Participação de ${m.model} no custo`}
                    />
                  </Td>
                  <Td $align="right" $numeric>{formatTokens(m.tokens.total)}</Td>
                </tr>
              );
            })}
          </tbody>
        </Table>
      </TableContainer>
    </Panel>
  );
}
