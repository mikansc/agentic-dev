---
trigger: always_on
description: Diretrizes obrigatórias para efeitos que resetam estado em frontend/ (chave estável, teste de nova referência, exceção explícita e gate hooks/no-identity-dep-reset), para chaves de cache derivadas de entidades (matriz de invalidação do WebSocket) e a proibição de `queryKey` literal (gate `no-restricted-syntax`), para erro de próxima página em useInfiniteQuery e para filtros sincronizados na URL (gate hooks/no-router-setter-in-timer-effect).
---

# Hooks, efeitos de reset e queries paginadas (`frontend/`)

Aplicam-se a todo código em `frontend/src/`. Os gates `hooks/no-identity-dep-reset` e `hooks/no-router-setter-in-timer-effect` (erro em `npm run lint`) bloqueiam, respectivamente, efeitos que resetam estado local com objeto/array/referência instável e efeitos com timer que dependem de setters instáveis de router.

## Chave estável para efeitos que resetam estado

Efeitos (`useEffect`/`useLayoutEffect`) que chamam um setter de `useState` local **DEVEM** depender de uma **chave estável** primitiva derivada de identidade, versão ou conteúdo do dado — nunca da identidade de objeto/array devolvida por query, refetch, cálculo ou prop.

- Exemplos de chave estável: `template.id + template.updated_at`, `JSON.stringify(parameters)`, uma string/booleano/número derivado dos campos.
- Leia o snapshot atual dentro do efeito via `useEffectEvent`: a chave dispara o reset e o event lê os dados mais recentes sem entrar nas dependências.
- Não dependa de `pipeline.data`, `items`, `parameters`, arrays inline ou resultados de chamadas (`items.filter(...)`).
- Se o efeito também deve reagir a estado local (ex.: `dirty`), inclua esse estado primitivo na chave/dependências e preserve o comportamento ao salvar.

```tsx
const resetKey = template ? `${template.id}:${template.updated_at}` : 'new';
const resetDraft = useEffectEvent(() => setDraft(templateToDraft(template)));
useEffect(() => {
  resetDraft();
}, [resetKey]);
```

## Teste de preservação com nova referência

Todo efeito de reset corrigido **DEVE** ter teste de regressão que simule um refetch/re-render com **nova referência** e mesmo conteúdo (ex.: `structuredClone(data)`) e prove que o estado local é preservado, sem reset nem commit extra. O teste deve falhar sem a correção (verificação negativa) e observar o estado/cache real quando a UI o mascara.

Inclua também um teste em que o conteúdo muda semanticamente e o estado é reidratado, para garantir que a chave estável continua detectando mudanças reais.

## Exceção explícita

Quando a identidade de referência for intencional — por exemplo, cada rejeição do backend é um evento novo mesmo com payload igual — registre a justificativa em comentário imediatamente antes do `useEffect`, no formato:

```tsx
// identity-dep-reset-exception: <justificativa objetiva do porquê a nova referência importa>
useEffect(() => { ... }, [error]);
```

Use exceções com parcimônia; não silencie o gate sem justificativa real. A regra ignora arquivos `*.test.*` e aceita o marcador `identity-dep-reset-exception` ou `identidade de referência intencional`.

## Chaves de cache derivadas de entidades

Toda factory de `queryKeys` (`frontend/src/hooks/useWebSocket.ts`) cujo dado vem de uma ou mais entidades do backend (cards, épicos, boards, agentes, ideias, máquinas...) **DEVE** declarar, em `queryKeyInvalidationMatrix` no mesmo arquivo, as entidades-fonte e os eventos `ServerEvent` que as mutam.

- Cada entrada mapeia `evento → efeito` (`invalidate`, `remove` ou `set`). Uma chave sem evento declara `events: {}` e **DEVE** registrar em `reason` por que nenhum evento a altera (ex.: mutação só pelo próprio usuário, polling com `refetchInterval`, dado global sem evento WebSocket).
- `applyServerEvent` **DEVE** aplicar o efeito declarado em todos os branches desses eventos. Chaves derivadas ou agregadas (opções de filtro, resumos, contagens) cobrem os eventos de **todas** as entidades-fonte — por exemplo, `archivedCardFilters` deriva de cards e de épicos e reage a `CARD_*` e `EPIC_*`.
- A ressincronização da reconexão (`onOpen` de `useWebSocket`) fica fora da matriz; ao criar uma chave que não pode perder eventos enquanto o socket está fechado, invalide-a também ali.
- Ao criar uma factory ou um evento novo, atualize a matriz no mesmo commit. O teste de contrato `frontend/src/hooks/useWebSocket.contract.test.ts` popula o cache com cada chave, aplica cada evento via `applyServerEvent` e falha quando: uma factory não tem entrada; uma chave sem evento não tem `reason`; um par declarado não produz o efeito; ou um evento não declarado altera a chave.
- Efeitos condicionais (ex.: `CARD_UPDATED` só invalida `archivedCards` quando o card foi arquivado) usam no contrato o evento de exemplo que exercita o branch e **DEVEM** ter teste de comportamento próprio em `frontend/src/hooks/useWebSocket.test.ts`, com verificação negativa conforme [frontend-tests.md](./frontend-tests.md).
- A matriz não descobre sozinha um evento esquecido na declaração: na revisão, confira as entidades-fonte da chave contra os eventos de todas elas.

### `queryKey` literal é proibida

Fora de `useWebSocket.ts`, nenhuma chamada do TanStack Query (`useQuery`, `invalidateQueries`, `getQueriesData`, `setQueriesData`, `removeQueries`...) **DEVE** receber `queryKey: [...]` literal: uma chave escrita à mão não passa pela matriz e deixa de ser invalidada quando o evento do WebSocket muda a entidade.

- Chave completa: use a factory de `queryKeys` (ex.: `queryKeys.repositoryAccess(projectId)`); chave nova entra em `queryKeys` e em `queryKeyInvalidationMatrix` no mesmo commit.
- Invalidação ou leitura parcial (todas as variantes de uma chave): use `queryKeyPrefixes` (`board`, `cardByKey`, `epic`, `agentCallGroups`, `auditEvents`), mantido em `useWebSocket.ts` junto das factories. Prefixos ficam fora de `queryKeys` porque o contrato popula toda chave de `queryKeys` e a aplica a cada evento; o contrato só confere que cada prefixo continua o início da chave da factory.
- O gate `no-restricted-syntax` de `frontend/eslint.config.js` falha o `npm run lint` para `queryKey: [...]` (também `'queryKey': [...]`), inclusive sob até dois invólucros: `as const`/`satisfies`/cast duplo (`as unknown as QueryKey`), `!`, ternário (`cond ? [...] : ...`) e `??`/`||`/`&&`. Ficam isentos `useWebSocket.ts` (o registro) e os testes (`*.test.*`), que semeiam o cache à mão. O teste do gate é `frontend/eslint/query-key-literal-gate.test.js`.
- Limitação: o gate só vê o valor direto da propriedade `queryKey`. Chave montada em variável (`const key = ['x']; useQuery({ queryKey: key })`), propriedade computada (`[name]: [...]`), array sob três ou mais invólucros ou dentro de chamada (`queryKey: f(['x'])`) e APIs de chave posicional (`setQueryData([...], ...)`, `getQueryData([...])`) não são pegas; confira-as na revisão e use `queryKeys`/`queryKeyPrefixes` também nelas.

## Erro de próxima página em `useInfiniteQuery`

No TanStack Query v5, uma falha de `fetchNextPage()` ou de refetch em background também muda `status` para `"error"` **mantendo** `data`; `isError`/`error` não distinguem falha da primeira página de falha incremental. Telas e componentes com `useInfiniteQuery` **DEVEM**:

- Só substituir o conteúdo por erro de tela cheia quando não houver dados carregados: `isError && data === undefined`.
- Com dados presentes, manter a lista, o total e os botões e exibir o erro de paginação/refetch em `Notice` inline junto à lista.
- Repetir apenas o que falhou: `isFetchNextPageError ? fetchNextPage() : refetch()`, com o botão desabilitado durante `isFetching`.

```tsx
const hasData = query.data !== undefined;
const retry = (
  <Button
    type="button"
    $size="sm"
    onClick={() => void (query.isFetchNextPageError ? query.fetchNextPage() : query.refetch())}
    disabled={query.isFetching}
  >
    Tentar novamente
  </Button>
);

if (query.isError && !hasData) return <Notice $tone="danger" role="alert" action={retry}>{message}</Notice>;
// ...lista já carregada...
{query.isError && hasData && <Notice $tone="danger" role="alert" action={retry}>{message}</Notice>}
```

Referência: `frontend/src/components/discover/NotesSourceScreen.tsx` e `frontend/src/components/discover/IssuesSourceScreen.tsx`.

Todo teste de erro de paginação **DEVE** cobrir a falha da página N>1, a preservação dos itens já carregados e o `offset` chamado no retry (ex.: `expect(spy).toHaveBeenLastCalledWith(expect.objectContaining({ offset: 1 }))`), com verificação negativa conforme [frontend-tests.md](./frontend-tests.md).

## Filtros sincronizados na URL

### Debounce e timers que gravam na URL

Efeitos (`useEffect`/`useLayoutEffect`) com `setTimeout`/`setInterval` que gravam filtros na URL **NÃO DEVEM** depender da identidade de `setSearchParams`/`setParams`/`navigate` (nem de `useCallback` que dependa deles). O setter de `useSearchParams` é recriado a cada mudança de URL; incluí-lo nas dependências reinicia o debounce quando outro filtro muda.

- Leia o setter atual via `useRef` (atualizado em efeito separado) ou `useEffectEvent` e dependa apenas do valor digitado e do valor atual da URL.
- O gate ESLint `hooks/no-router-setter-in-timer-effect` (em `frontend/eslint/hooks/rules/no-router-setter-in-timer-effect.js`) falha em `npm run lint` quando um efeito com `setTimeout`/`setInterval` inclui setter de `useSearchParams`/`useNavigate` (ou `useCallback` dependente dele) nas dependências.
- Quando reiniciar o timer a cada navegação for intencional, registre a justificativa imediatamente antes do efeito com o marcador `// router-setter-timer-exception: <motivo>` (ou `identidade do setter intencional`).
- Todo debounce de URL **DEVE** ter teste com fake timers que altera outro filtro/parâmetro dentro da janela do debounce e prova que o timer não foi reiniciado (referência: `frontend/src/hooks/useFinishedFilters.test.tsx`).

### Paginação infinita filtrada

Quando a chave normalizada de `useInfiniteQuery` muda ao trocar filtros, descarte a variante anterior do cache para que voltar a um filtro comece em `offset: 0` sem restaurar páginas antigas nem refazer cada página acumulada:

```tsx
const queryKey = useMemo(() => queryKeys.notesList(filterParams), [filterParams]);
const previousKey = useRef<readonly unknown[] | null>(null);

useEffect(() => {
  const previous = previousKey.current;
  previousKey.current = queryKey;
  if (previous && JSON.stringify(previous) !== JSON.stringify(queryKey)) {
    queryClient.removeQueries({ queryKey: previous, exact: true });
  }
}, [queryKey, queryClient]);
```

- Referências: `frontend/src/pages/FinishedPage.tsx`, `frontend/src/pages/NotesPage.tsx` e `frontend/src/components/discover/NotesSourceScreen.tsx`.
- **Exceção conhecida:** `frontend/src/components/discover/IssuesSourceScreen.tsx` mantém `staleTime` de 60 s sem descarte para evitar rate limit da API do GitHub; não aplique descarte lá sem revisar esse contrato.
- Todo `useInfiniteQuery` com filtros **DEVE** ter teste de regressão: carregar página 2, trocar o filtro, voltar ao filtro anterior com refetch pendente e verificar chamada com `offset: 0`, cache com no máximo 1 página e ausência do item da página 2 (com verificação negativa conforme [frontend-tests.md](./frontend-tests.md)).
