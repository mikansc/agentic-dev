import { screen } from '@testing-library/react';
import { makeModel } from '../../test/factories';
import { renderWithProviders } from '../../test/utils';
import { AgentNotices, COMMAND_NOTICE, HARNESS_NOTICE, agentNoticeMessages } from './AgentNotices';

const claude = makeModel({ id: 'c', harness: 'claude' });
const codex = makeModel({ id: 'x', harness: 'codex' });
const agy = makeModel({ id: 'g', harness: 'agy' });

const messages = (model: typeof claude | null, fallbackModel: typeof claude | null, command: string | null = null) =>
  agentNoticeMessages({ agentName: 'Dev', model, fallbackModel, command });

describe('agentNoticeMessages with Codex', () => {
  it('warns when Codex is the primary model', () => {
    expect(messages(codex, null)).toEqual([HARNESS_NOTICE]);
  });

  it('warns when Codex is only the fallback of a Claude agent', () => {
    expect(messages(claude, codex)).toEqual([HARNESS_NOTICE]);
  });

  it('warns for Codex as the fallback of an agent without a model, which counts as Claude', () => {
    expect(messages(null, codex)).toEqual([HARNESS_NOTICE]);
  });

  it('does not warn with Claude only, with or without a Claude fallback', () => {
    expect(messages(claude, null)).toEqual([]);
    expect(messages(claude, makeModel({ id: 'c2', harness: 'claude' }))).toEqual([]);
    expect(messages(null, null)).toEqual([]);
  });

  it('keeps warning for other non-Claude tools and shows a single notice for several', () => {
    expect(messages(agy, null)).toEqual([HARNESS_NOTICE]);
    expect(messages(codex, agy)).toEqual([HARNESS_NOTICE]);
  });

  it('shows only the command notice when a custom command replaces the model', () => {
    expect(messages(codex, codex, 'make run')).toEqual([COMMAND_NOTICE]);
  });
});

describe('AgentNotices', () => {
  it('renders the accordion with the harness notice for a Codex primary model', () => {
    renderWithProviders(
      <AgentNotices agentName="Dev" model={codex} fallbackModel={null} command={null} />,
    );
    expect(screen.getByText('Avisos (1)')).toBeInTheDocument();
    expect(screen.getByText(HARNESS_NOTICE)).toBeInTheDocument();
  });

  it('renders nothing for a Claude-only agent', () => {
    renderWithProviders(<AgentNotices agentName="Dev" model={claude} fallbackModel={null} command={null} />);
    expect(screen.queryByText(/Avisos/)).not.toBeInTheDocument();
  });
});
