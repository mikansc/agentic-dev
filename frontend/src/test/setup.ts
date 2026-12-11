import '@testing-library/jest-dom/vitest';
import { afterEach, vi } from 'vitest';

// Fake timers are opt-in per test; restoring them here keeps one test from leaking timers into the next.
afterEach(() => {
  vi.useRealTimers();
});
