import { RuleTester } from 'eslint';
import tseslint from 'typescript-eslint';
import { describe, it } from 'vitest';
import rule from './no-router-setter-in-timer-effect.js';

RuleTester.describe = describe;
RuleTester.it = it;
RuleTester.itOnly = it.only;

const ruleTester = new RuleTester({
  languageOptions: {
    parser: tseslint.parser,
    parserOptions: {
      ecmaVersion: 'latest',
      sourceType: 'module',
      ecmaFeatures: { jsx: true },
    },
  },
});

ruleTester.run('no-router-setter-in-timer-effect', rule, {
  valid: [
    {
      name: 'accepts a timer effect that reads setParams via ref',
      code: `
        import { useEffect, useRef, useState } from 'react';
        import { useSearchParams } from 'react-router';

        export function useFilters() {
          const [params, setParams] = useSearchParams();
          const setParamsRef = useRef(setParams);
          useEffect(() => {
            setParamsRef.current = setParams;
          }, [setParams]);
          const urlQKey = params.get('q') ?? '';
          const [qInput, setQInput] = useState(urlQKey);

          useEffect(() => {
            if (qInput === urlQKey) return;
            const timer = setTimeout(() => {
              setParamsRef.current((prev) => prev, { replace: true });
            }, 400);
            return () => clearTimeout(timer);
          }, [qInput, urlQKey]);
        }
      `,
    },
    {
      name: 'accepts a timer effect that reads navigate via useEffectEvent',
      code: `
        import { useEffect, useEffectEvent } from 'react';
        import { useNavigate } from 'react-router';

        export function useRedirect(target: string) {
          const navigate = useNavigate();
          const go = useEffectEvent(() => navigate(target));

          useEffect(() => {
            const timer = setTimeout(() => {
              go();
            }, 500);
            return () => clearTimeout(timer);
          }, [target]);
        }
      `,
    },
    {
      name: 'accepts a non-timer effect depending on setParams',
      code: `
        import { useEffect } from 'react';
        import { useSearchParams } from 'react-router';

        export function useSync(key: string) {
          const [, setParams] = useSearchParams();
          useEffect(() => {
            setParams({ key }, { replace: true });
          }, [key, setParams]);
        }
      `,
    },
    {
      name: 'accepts a non-timer effect depending on navigate',
      code: `
        import { useEffect } from 'react';
        import { useNavigate } from 'react-router';

        export function useRedirect(shouldRedirect: boolean) {
          const navigate = useNavigate();
          useEffect(() => {
            if (shouldRedirect) navigate('/home');
          }, [shouldRedirect, navigate]);
        }
      `,
    },
    {
      name: 'accepts an explicit router-setter-timer-exception comment',
      code: `
        import { useEffect } from 'react';
        import { useSearchParams } from 'react-router';

        export function useFilters(qInput: string, urlQKey: string) {
          const [, setParams] = useSearchParams();
          // router-setter-timer-exception: reiniciar o timer a cada mudança de URL é intencional.
          useEffect(() => {
            if (qInput === urlQKey) return;
            const timer = setTimeout(() => setParams({ q: qInput }), 400);
            return () => clearTimeout(timer);
          }, [qInput, urlQKey, setParams]);
        }
      `,
    },
    {
      name: 'accepts the alternative identidade do setter intencional exception comment',
      code: `
        import { useEffect } from 'react';
        import { useSearchParams } from 'react-router';

        export function useFilters(qInput: string, urlQKey: string) {
          const [, setParams] = useSearchParams();
          // identidade do setter intencional: debounce deve reiniciar quando a URL muda.
          useEffect(() => {
            if (qInput === urlQKey) return;
            const timer = setTimeout(() => setParams({ q: qInput }), 400);
            return () => clearTimeout(timer);
          }, [qInput, urlQKey, setParams]);
        }
      `,
    },
    {
      name: 'accepts a timer effect depending on a useCallback that does not depend on router setters',
      code: `
        import { useCallback, useEffect } from 'react';
        import { useSearchParams } from 'react-router';

        export function useFilters(onDone: () => void) {
          const [, setParams] = useSearchParams();
          const notify = useCallback(() => onDone(), [onDone]);
          useEffect(() => {
            const timer = setTimeout(() => notify(), 300);
            return () => clearTimeout(timer);
          }, [notify]);
        }
      `,
    },
  ],
  invalid: [
    {
      name: 'reports setTimeout effect depending on useSearchParams setter (previous FinishedFilters bug)',
      code: `
        import { useEffect } from 'react';
        import { useSearchParams } from 'react-router';

        export function useFinishedFilters(qInput: string, urlQKey: string) {
          const [, setParams] = useSearchParams();
          useEffect(() => {
            if (qInput === urlQKey) return;
            const timer = setTimeout(() => {
              setParams((prev) => prev, { replace: true });
            }, 400);
            return () => clearTimeout(timer);
          }, [qInput, urlQKey, setParams]);
        }
      `,
      errors: [
        {
          messageId: 'routerSetterInTimerEffect',
          data: { dependency: 'setParams' },
        },
      ],
    },
    {
      name: 'reports setInterval effect depending on useNavigate',
      code: `
        import { useEffect } from 'react';
        import { useNavigate } from 'react-router';

        export function usePollingRedirect(path: string) {
          const navigate = useNavigate();
          useEffect(() => {
            const timer = setInterval(() => {
              navigate(path);
            }, 1000);
            return () => clearInterval(timer);
          }, [path, navigate]);
        }
      `,
      errors: [
        {
          messageId: 'routerSetterInTimerEffect',
          data: { dependency: 'navigate' },
        },
      ],
    },
    {
      name: 'reports timer effect using window.setTimeout depending on a useCallback wrapping setParams',
      code: `
        import { useCallback, useEffect } from 'react';
        import { useSearchParams } from 'react-router';

        export function useFilters(qInput: string, urlQKey: string) {
          const [, setSearchParams] = useSearchParams();
          const applyQuery = useCallback(
            (q: string) => setSearchParams({ q }, { replace: true }),
            [setSearchParams],
          );
          useEffect(() => {
            if (qInput === urlQKey) return;
            const timer = window.setTimeout(() => applyQuery(qInput), 400);
            return () => window.clearTimeout(timer);
          }, [qInput, urlQKey, applyQuery]);
        }
      `,
      errors: [
        {
          messageId: 'routerSetterInTimerEffect',
          data: { dependency: 'applyQuery' },
        },
      ],
    },
    {
      name: 'reports useLayoutEffect with setTimeout depending on transitive useCallback',
      code: `
        import { useCallback, useLayoutEffect } from 'react';
        import { useNavigate } from 'react-router';

        export function useDelayedNav(to: string) {
          const go = useNavigate();
          const inner = useCallback(() => go(to), [go, to]);
          const outer = useCallback(() => inner(), [inner]);
          useLayoutEffect(() => {
            const timer = setTimeout(() => outer(), 200);
            return () => clearTimeout(timer);
          }, [outer]);
        }
      `,
      errors: [
        {
          messageId: 'routerSetterInTimerEffect',
          data: { dependency: 'outer' },
        },
      ],
    },
    {
      name: 'does not let an exception comment before the second effect suppress the first',
      code: `
        import { useEffect } from 'react';
        import { useSearchParams } from 'react-router';

        export function useFilters(qInput: string, urlQKey: string) {
          const [, setParams] = useSearchParams();
          useEffect(() => {
            const timer = setTimeout(() => setParams({ q: qInput }), 400);
            return () => clearTimeout(timer);
          }, [qInput, setParams]);

          // router-setter-timer-exception: only for the second effect.
          useEffect(() => {
            const timer = setTimeout(() => setParams({ q: urlQKey }), 400);
            return () => clearTimeout(timer);
          }, [urlQKey, setParams]);
        }
      `,
      errors: [
        {
          messageId: 'routerSetterInTimerEffect',
          data: { dependency: 'setParams' },
          line: 10,
        },
      ],
    },
    {
      name: 'does not let an exception comment before return suppress the preceding effect',
      code: `
        import { useEffect } from 'react';
        import { useSearchParams } from 'react-router';

        export function Probe({ qInput }: { qInput: string }) {
          const [, setParams] = useSearchParams();
          useEffect(() => {
            const timer = setTimeout(() => setParams({ q: qInput }), 400);
            return () => clearTimeout(timer);
          }, [qInput, setParams]);
          // router-setter-timer-exception: note about something else.
          return null;
        }
      `,
      errors: [
        {
          messageId: 'routerSetterInTimerEffect',
          data: { dependency: 'setParams' },
          line: 10,
        },
      ],
    },
    {
      name: 'does not let an exception comment after the hook suppress its effect',
      code: `
        import { useEffect } from 'react';
        import { useSearchParams } from 'react-router';

        export function useTest(qInput: string) {
          const [, setParams] = useSearchParams();
          useEffect(() => {
            const timer = setTimeout(() => setParams({ q: qInput }), 400);
            return () => clearTimeout(timer);
          }, [qInput, setParams]);
        }

        // router-setter-timer-exception: applies to useOther only.
        export function useOther(qInput: string) {
          const [, setParams] = useSearchParams();
          useEffect(() => {
            const timer = setTimeout(() => setParams({ q: qInput }), 400);
            return () => clearTimeout(timer);
          }, [qInput, setParams]);
        }
      `,
      errors: [
        {
          messageId: 'routerSetterInTimerEffect',
          data: { dependency: 'setParams' },
          line: 10,
        },
        {
          messageId: 'routerSetterInTimerEffect',
          data: { dependency: 'setParams' },
          line: 19,
        },
      ],
    },
    {
      name: 'does not let a trailing exception comment on the previous statement suppress the next effect',
      code: `
        import { useEffect } from 'react';
        import { useSearchParams } from 'react-router';

        export function useFilters(qInput: string) {
          const [, setParams] = useSearchParams(); // router-setter-timer-exception: not for the effect below
          useEffect(() => {
            const timer = setTimeout(() => setParams({ q: qInput }), 400);
            return () => clearTimeout(timer);
          }, [qInput, setParams]);
        }
      `,
      errors: [
        {
          messageId: 'routerSetterInTimerEffect',
          data: { dependency: 'setParams' },
          line: 10,
        },
      ],
    },
  ],
});
