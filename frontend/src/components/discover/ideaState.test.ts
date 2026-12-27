import { describe, expect, it } from 'vitest';
import { makeIdea, makeIdeaMessage, makeIdeaTurn } from '../../test/factories';
import { BLOCK_NOT_STARTED, BLOCK_TURN, chatBlockReason, contextReadOf, isHttpUrl, MAX_IDEA_TITLE_LENGTH, normalizeIdeaTitle, titleLength } from './ideaState';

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

describe('contextReadOf', () => {
  const payload = { files: [{ id: 'f1', name: 'regras.md', char_count: 10 }], links: [] };

  it('reads the payload of a context message only', () => {
    expect(contextReadOf(makeIdeaMessage({ kind: 'context', author: 'system', payload }))).toEqual(payload);
    expect(contextReadOf(makeIdeaMessage({ kind: 'text', payload }))).toBeNull();
    expect(contextReadOf(makeIdeaMessage({ kind: 'context', author: 'system', payload: null }))).toBeNull();
  });
});

describe('isHttpUrl', () => {
  it.each([
    ['https://exemplo.com/a', true],
    ['HTTP://exemplo.com', true],
    ['javascript:alert(1)', false],
    ['mailto:a@exemplo.com', false],
    ['exemplo.com/a', false],
    ['', false],
  ])('%s -> %s', (url, expected) => {
    expect(isHttpUrl(url)).toBe(expected);
  });
});

describe('title helpers', () => {
  it('turns runs of line breaks and tabs into one space and trims the ends', () => {
    expect(normalizeIdeaTitle('  Exportar\r\n\n relatórios\t\tem PDF \n')).toBe('Exportar  relatórios em PDF');
    expect(normalizeIdeaTitle('<b>negrito</b> https://x.com')).toBe('<b>negrito</b> https://x.com');
    expect(normalizeIdeaTitle(' \n\t ')).toBe('');
  });

  it('counts code points, so an emoji is one character', () => {
    expect(titleLength('a😀b')).toBe(3);
    expect(MAX_IDEA_TITLE_LENGTH).toBe(120);
  });
});
