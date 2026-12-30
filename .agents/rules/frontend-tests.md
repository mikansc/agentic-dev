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

## Isolamento de rede
- Testes de frontend NUNCA fazem requisições HTTP reais: todo método de `api` chamado por componente, página ou rota renderizada DEVE ser mockado com `vi.spyOn(api, ...)` no teste ou no `beforeEach` do arquivo.
- Ao adicionar uma chamada nova de `api` a uma página ou componente já coberto por teste, atualize os mocks de todos os testes que o renderizam (inclusive `src/routes/AppRoutes.test.tsx`).
- O setup global (`frontend/src/test/setup.ts`, guarda em `src/test/networkGuard.ts`) troca o adaptador do `http` por um que rejeita a requisição e falha o teste no `afterEach`, mesmo quando a página engole o erro. Não afrouxe o guarda: mocke o método.
- Para cenário de falha, use `mockRejectedValue(...)` no método de `api`; não dependa de a rede falhar.
- Testes que exercitam o próprio cliente HTTP sobrescrevem `http.defaults.adapter` no teste (veja `src/services/api.test.ts`); o setup reinstala o guarda depois de cada teste, então faça o override no próprio teste ou em `beforeEach`, não em `beforeAll`.

## user-event
- Use o helper `setupUser` de `src/test/utils` (`userEvent.setup({ delay: null })`); não chame `userEvent.click/type/keyboard` diretamente.
- Com fake timers, passe `advanceTimers: vi.advanceTimersByTime` no setup: `setupUser({ advanceTimers: vi.advanceTimersByTime })`.

## Imports
- Testes de unidade não importam a app/routes inteiras nem libs pesadas (`styled-components`, `recharts`, `dnd-kit`, `react-markdown`): use `vi.mock` quando o componente as puxar.
- Importe factories direto de `src/test/factories`; `src/test/utils` carrega providers (react-query, styled-components, router) e não reexporta factories.
- Importe helpers pontuais (`LocationProbe`, `errors`) do módulo que os define, não do agregador.

## Escopo do teste
- Prefira componente ou hook à página inteira; renderize o mínimo necessário.
- Use `renderWithProviders` só quando o teste realmente precisar de tema, router ou react-query.

## Regressão
- **Verificação negativa:** todo teste adicionado/alterado para travar uma correção de bug ou uma guarda de comportamento de UI (incluindo ausência de ações) DEVE ser validado removendo-se localmente a correção/guarda (ou a linha protegida) e confirmando que o teste falha; registre a verificação na seção `## Verificação negativa` do corpo do PR desde a abertura (um item por teste: o que foi removido e que o teste falhou; `Não se aplica: <motivo>` quando não couber; a resposta em thread de review fica restrita aos testes adicionados durante a correção da revisão). O gate `PR evidence` (`.github/workflows/pr-evidence.yml`, `scripts/pr_evidence.py`) falha o PR que altera arquivos de teste sem a seção preenchida e roda de novo ao editar o corpo.
- **Expectativa independente da implementação:** valores esperados DEVEM ser literais ou calculados por caminho independente da função/componente sob teste (nunca `expect(f(x)).toBe(f(x))` ou usando o mesmo helper de formatação); datas e formatações devem fixar o fuso ou afirmar o formato e o valor esperado de forma independente. A regra `tests/no-tautological-expect` (`npm run lint`) bloqueia chamadas idênticas nos dois lados de `expect`/`expect.soft` em `src/**/*.{test,spec}.{ts,tsx}`; exceções pontuais exigem comentário no próprio statement com `tautological-expect-exception` (ou `asserção tautológica intencional`) e justificativa objetiva.
- **Asserção no estado que renderiza:** asserções de ausência ou presença de ações em abas, modais ou painéis condicionais DEVEM ser feitas após ativar a aba/estado que monta o componente; teste de ausência de ações deve apontar o componente real que as renderiza e ser validado com verificação negativa removendo a guarda.
- **Observe o estado real quando a UI o mascara:** se o ramo de renderização esconder o estado residual (ex.: erro antigo filtrado por `conflict`/`errorCode`), o teste DEVE observar a fonte da verdade — por exemplo `QueryClient`/`MutationCache` (`subscribe` em `observerRemoved`) — em vez de depender apenas de `queryByText`/`queryByRole`.
- **Harness fiel à produção:** testes de política de retry/refetch DEVEM configurar um `QueryClient` com a política equivalente à de produção (`frontend/src/App.tsx`: `retry: 1` e `refetchOnWindowFocus: false`), não confiar no `retry: false` de `renderWithProviders` (`frontend/src/test/utils.tsx`). Encurte apenas os atrasos (ex.: `retryDelay: 0`) para manter a suíte rápida.

## waitFor / findBy*
- Use apenas quando houver asserção assíncrona real; mantenha timeouts curtos e nunca dependa de tempo.
- Prefira `await` de uma chamada já disparada e asserção síncrona em seguida a polling com `waitFor`.
- `findBy*` espera até 1s por padrão; se o estado já estiver resolvido, use `getBy*`/`queryBy*`.
- `findBy*` só espera o elemento aparecer, não uma mudança de texto ou atributo. Para um elemento sempre montado (ex.: `LocationProbe`), espere a condição com `waitFor(() => expect(getBy...).toHaveTextContent(...))` ou use `findByText` com o valor esperado (regra `tests/no-findby-location-probe` no `npm run lint`).

## Configuração do vitest (`frontend/vite.config.ts`)
- Não usar `isolate: false` (vaza estado entre arquivos de teste).
- Mudanças em `pool`, `deps.optimizer` ou ambiente devem ser medidas antes/depois com a suíte completa e justificadas no PR.

## Budget
- Ao adicionar/alterar um arquivo, rode `npx vitest run <arquivo>` (ou `npm test -- <arquivo>`); nenhum teste deve passar de ~250ms sem justificativa (ex.: integração inevitável).
- Baseline de referência da suíte: mediana ~60ms, p90 ~483ms.
