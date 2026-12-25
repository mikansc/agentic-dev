import { useEffect, useRef, useState } from 'react';
import { useSearchParams } from 'react-router';

/**
 * A text parameter of the URL edited through an input: `input` is the immediate value for the field,
 * `applied` is the value in the URL, which only changes `delayMs` after the last keystroke (written
 * with `replace`, keeping the other parameters). External navigation to another value resets `input`.
 */
export function useDebouncedSearchParam(key: string, delayMs: number) {
  const [params, setParams] = useSearchParams();
  // `useSearchParams` recreates the setter on every URL change; the timer reads the current one by
  // ref so another filter changing does not restart the countdown.
  const setParamsRef = useRef(setParams);
  useEffect(() => {
    setParamsRef.current = setParams;
  }, [setParams]);
  // `String(...)` keeps the primitive explicit for the reset effect below.
  const applied = String(params.get(key) ?? '');
  const [input, setInput] = useState(applied);
  // Last value written by this hook: avoids reading the echo of its own write as an external
  // navigation and discarding what the user kept typing.
  const written = useRef<string | null>(null);

  useEffect(() => {
    if (written.current === applied) {
      written.current = null;
      return;
    }
    setInput(applied);
  }, [applied]);

  useEffect(() => {
    if (input === applied) return;
    const timer = setTimeout(() => {
      written.current = input;
      setParamsRef.current(
        (prev) => {
          const next = new URLSearchParams(prev);
          if (input) next.set(key, input);
          else next.delete(key);
          return next;
        },
        { replace: true },
      );
    }, delayMs);
    return () => clearTimeout(timer);
  }, [input, applied, key, delayMs]);

  return { input, setInput, applied };
}
