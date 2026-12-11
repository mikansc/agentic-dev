---
trigger: always_on
description: Convenções dos testes de frontend (vitest) para manter a suíte rápida e determinística.
---

# Testes de frontend (`frontend/`)

Aplicam-se a todo arquivo `*.test.ts` e `*.test.tsx` em `frontend/src/`.

## Timers e relógio
- Componente ou hook com `setTimeout`/`setInterval` (debounce, polling, feedback temporizado) DEVE ser testado com fake timers:
  `vi.useFakeTimers({ shouldAdvanceTime: true })` e avanço explícito com `vi.advanceTimersByTime(...)` ou
  `await vi.advanceTimersByTimeAsync(...)` quando o timer dispara promessas.
- Não dependa de espera de relógio real (`await new Promise((r) => setTimeout(r, ...))`) nem de `waitFor` para timers.
- O setup global (`frontend/src/test/setup.ts`) restaura `vi.useRealTimers()` depois de cada teste, então ative os fake timers no próprio teste/hook.
- Quando o avanço do relógio atualizar estado do React, envolva-o em `act(() => vi.advanceTimersByTime(...))` ou use a variante async para evitar warnings e testes instáveis.

## user-event
- Use o helper `setupUser` de `src/test/utils` (`userEvent.setup({ delay: null })`); não chame `userEvent.click/type/keyboard` diretamente.
- Com fake timers, passe `advanceTimers: vi.advanceTimersByTime` no setup: `setupUser({ advanceTimers: vi.advanceTimersByTime })`.

## Imports
- Testes de unidade não importam a app/routes inteiras nem libs pesadas (`styled-components`, `recharts`, `dnd-kit`, `react-markdown`): use `vi.mock` quando o componente as puxar.
- Importe factories direto de `src/test/factories`; `src/test/utils` reexporta as factories, mas também carrega providers (react-query, styled-components, router).
- Importe helpers pontuais (`LocationProbe`, `errors`) do módulo que os define, não do agregador.

## Escopo do teste
- Prefira componente ou hook à página inteira; renderize o mínimo necessário.
- Use `renderWithProviders` só quando o teste realmente precisar de tema, router ou react-query.

## waitFor / findBy*
- Use apenas quando houver asserção assíncrona real; mantenha timeouts curtos e nunca dependa de tempo.
- Prefira `await` de uma chamada já disparada e asserção síncrona em seguida a polling com `waitFor`.
- `findBy*` espera até 1s por padrão; se o estado já estiver resolvido, use `getBy*`/`queryBy*`.

## Configuração do vitest (`frontend/vite.config.ts`)
- Não usar `isolate: false` (vaza estado entre arquivos de teste).
- Mudanças em `pool`, `deps.optimizer` ou ambiente devem ser medidas antes/depois com a suíte completa e justificadas no PR.

## Budget
- Ao adicionar/alterar um arquivo, rode `npx vitest run <arquivo>` (ou `npm test -- <arquivo>`); nenhum teste deve passar de ~250ms sem justificativa (ex.: integração inevitável).
- Baseline de referência da suíte: mediana ~60ms, p90 ~483ms.
