import { describe, expect, it } from 'vitest';
import { makeIdea, makeIdeaTurn } from '../../test/factories';
import { BLOCK_NOT_STARTED, BLOCK_TURN, chatBlockReason } from './ideaState';

describe('chatBlockReason', () => {
  it('blocks an idea awaiting its refinement with the reason to start it', () => {
    expect(chatBlockReason(makeIdea({ status: 'awaiting', messages: [], started_at: null }))).toBe(
      'Inicie o refinamento para conversar com o agente',
    );
  });

  it('keeps the other reasons for the ideas already started', () => {
    expect(chatBlockReason(makeIdea())).toBeNull();
    expect(chatBlockReason(makeIdea({ active_turn: makeIdeaTurn() }))).toBe(BLOCK_TURN);
    expect(BLOCK_NOT_STARTED).not.toBe(BLOCK_TURN);
  });
});
