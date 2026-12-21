import '@testing-library/jest-dom/vitest';
import { afterEach, vi } from 'vitest';

// Node-environment tests have no `window`, which api.ts reads on import, and never reach the HTTP client.
const guard = typeof window === 'undefined' ? null : await import('./networkGuard');
guard?.installNetworkGuard();

afterEach(() => {
  // Fake timers are opt-in per test; restoring them here keeps one test from leaking timers into the next.
  vi.useRealTimers();
  if (!guard) return;
  // A test may have swapped the adapter to exercise the HTTP client; the next one starts guarded again.
  guard.installNetworkGuard();
  const blocked = guard.takeBlockedRequests();
  if (blocked.length > 0) throw new Error(guard.networkGuardMessage(blocked));
});
