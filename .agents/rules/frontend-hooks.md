---
trigger: always_on
description: Diretrizes obrigatórias para efeitos que resetam estado em frontend/ (chave estável, teste de nova referência, exceção explícita e gate hooks/no-identity-dep-reset) e para erro de próxima página em useInfiniteQuery.
---

# Hooks, efeitos de reset e queries paginadas (`frontend/`)

Aplicam-se a todo código em `frontend/src/`. O gate `hooks/no-identity-dep-reset` (erro em `npm run lint`) bloqueia efeitos que resetam estado local usando objeto/array/referência instável nas dependências.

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
