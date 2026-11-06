import styled from "styled-components";
import { Panel } from "../../styles/ui";
import type { UsageModelRow } from "../../types/api";
import { formatTokens, formatUsd } from "../../utils/formatUsage";
import { UsageTable } from "./UsageAgentTable";
import { CALCULATED_HINT, CALCULATED_LABEL, MIXED_HINT } from "./labels";
import { EstimateHint } from "./UsageCards";

const CostBadge = styled.span`
  margin-left: 6px;
  padding: 1px 6px;
  border-radius: 999px;
  font-size: 11px;
  color: ${({ theme }) => theme.colors.textMuted};
  background: ${({ theme }) => theme.colors.surfaceRaised};
`;

const Share = styled.span<{ $ratio: number }>`
  display: inline-block;
  width: 80px;
  height: 6px;
  margin-left: 8px;
  border-radius: 3px;
  background: ${({ theme }) => theme.colors.surfaceRaised};
  vertical-align: middle;
  &::after {
    content: "";
    display: block;
    width: ${({ $ratio }) => `${Math.round($ratio * 100)}%`};
    height: 100%;
    border-radius: 3px;
    background: ${({ theme }) => theme.colors.primary};
  }
`;

export function UsageModelTable({ models }: { models: UsageModelRow[] }) {
  const max = Math.max(0, ...models.map((m) => m.cost_usd ?? 0));
  return (
    <Panel aria-label="Consumo por modelo">
      <UsageTable>
        <thead>
          <tr>
            <th>Modelo</th>
            <th>
              Custo <EstimateHint />
            </th>
            <th>Tokens</th>
          </tr>
        </thead>
        <tbody>
          {models.map((m) => {
            const ratio = max ? (m.cost_usd ?? 0) / max : 0;
            return (
              <tr key={m.model}>
                <td>
                  <code>{m.model}</code>
                </td>
                <td>
                  {formatUsd(m.cost_usd)}
                  {(m.cost_source === "calculated" || m.cost_source === "mixed") && (
                    <CostBadge title={m.cost_source === "mixed" ? MIXED_HINT : CALCULATED_HINT}>
                      {CALCULATED_LABEL}
                    </CostBadge>
                  )}
                  <Share
                    data-testid="model-share"
                    data-ratio={ratio.toFixed(2)}
                    $ratio={ratio}
                    aria-hidden
                  />
                </td>
                <td>{formatTokens(m.tokens.total)}</td>
              </tr>
            );
          })}
        </tbody>
      </UsageTable>
    </Panel>
  );
}
