import { useEffect } from 'react';

/** Sets the browser tab title to "<parts> · Agentic Dev". */
export function useDocumentTitle(...parts: (string | undefined)[]): void {
  const title = [...parts.filter(Boolean), 'Agentic Dev'].join(' · ');
  useEffect(() => {
    document.title = title;
  }, [title]);
}
