import { act, renderHook } from '@testing-library/react';
import { useCardSelection } from './useCardSelection';

describe('useCardSelection', () => {
  it('selects all and reports the count (FR-017)', () => {
    const { result } = renderHook(() => useCardSelection('board'));
    act(() => result.current.start());
    act(() => result.current.selectAll(['a', 'b', 'c']));
    expect(result.current.count).toBe(3);
    expect(result.current.isSelected('b')).toBe(true);
  });

  it('selects a range between two cards', () => {
    const { result } = renderHook(() => useCardSelection('board'));
    act(() => result.current.selectRange('a', 'c', ['a', 'b', 'c', 'd']));
    expect([...result.current.selectedIds].sort()).toEqual(['a', 'b', 'c']);
  });

  it('resets when the board changes', () => {
    const { result, rerender } = renderHook(({ key }) => useCardSelection(key), { initialProps: { key: 'b1' } });
    act(() => result.current.selectAll(['a']));
    expect(result.current.count).toBe(1);
    rerender({ key: 'b2' });
    expect(result.current.count).toBe(0);
  });
});
