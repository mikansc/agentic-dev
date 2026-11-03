import { act, renderHook } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { draftKey, useApprovalDraft } from './useApprovalDraft';

afterEach(() => {
  window.localStorage.clear();
  vi.restoreAllMocks();
});

describe('useApprovalDraft', () => {
  it('defaults to Aprovado and stores the choices per revision', () => {
    const { result } = renderHook(() => useApprovalDraft('e1', 2));
    expect(result.current.choiceOf('D1')).toEqual({ state: 'approved', comment: '' });
    act(() => result.current.update('D1', { state: 'review' }));
    act(() => result.current.update('D1', { comment: 'E o refresh?' }));
    expect(result.current.inReview).toEqual([{ key: 'D1', comment: 'E o refresh?' }]);
    expect(JSON.parse(window.localStorage.getItem(draftKey('e1', 2))!)).toEqual({
      D1: { state: 'review', comment: 'E o refresh?' },
    });
    // Back to Aprovado without a comment: nothing left to keep.
    act(() => result.current.update('D1', { state: 'approved', comment: '' }));
    expect(window.localStorage.getItem(draftKey('e1', 2))).toBeNull();
  });

  it('restores a saved draft and clears it after sending', () => {
    window.localStorage.setItem(draftKey('e1', 1), JSON.stringify({ D2: { state: 'review', comment: '' } }));
    const { result } = renderHook(() => useApprovalDraft('e1', 1));
    expect(result.current.inReview).toEqual([{ key: 'D2', comment: null }]);
    act(() => result.current.clear());
    expect(result.current.inReview).toEqual([]);
    expect(window.localStorage.getItem(draftKey('e1', 1))).toBeNull();
  });

  it('drops the draft of an older revision when the revision changes', () => {
    window.localStorage.setItem(draftKey('e1', 1), JSON.stringify({ D1: { state: 'review', comment: 'x' } }));
    window.localStorage.setItem(draftKey('e2', 1), JSON.stringify({ D1: { state: 'review', comment: 'y' } }));
    const { result, rerender } = renderHook(({ rev }) => useApprovalDraft('e1', rev), { initialProps: { rev: 1 } });
    expect(result.current.inReview).toHaveLength(1);
    rerender({ rev: 2 });
    expect(result.current.inReview).toEqual([]);
    expect(window.localStorage.getItem(draftKey('e1', 1))).toBeNull();
    expect(window.localStorage.getItem(draftKey('e2', 1))).not.toBeNull();
  });

  it('works without storage', () => {
    vi.spyOn(Storage.prototype, 'setItem').mockImplementation(() => {
      throw new Error('quota');
    });
    vi.spyOn(Storage.prototype, 'getItem').mockImplementation(() => {
      throw new Error('denied');
    });
    const { result } = renderHook(() => useApprovalDraft('e1', 1));
    act(() => result.current.update('D1', { state: 'review' }));
    expect(result.current.inReview).toEqual([{ key: 'D1', comment: null }]);
  });
});
