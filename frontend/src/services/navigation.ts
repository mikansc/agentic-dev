/** Full-page redirect. Kept behind a function so tests can intercept it. */
export function redirectTo(path: string): void {
  window.location.assign(path);
}
