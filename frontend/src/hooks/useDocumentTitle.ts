import { useEffect } from 'react';
import { useAppSettings } from './useAppSettings';

/** Sets the browser tab title to "<parts> · <instance name>"; just "<parts>" while the name loads. */
export function useDocumentTitle(...parts: (string | undefined)[]): void {
  const instanceName = useAppSettings().data?.instance_name;
  const title = [...parts, instanceName].filter(Boolean).join(' · ');
  useEffect(() => {
    document.title = title;
  }, [title]);
}
