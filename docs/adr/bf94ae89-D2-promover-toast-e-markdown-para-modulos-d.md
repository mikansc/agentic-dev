# ADR: Módulos dedicados `ui/toast.tsx` e `ui/markdown.tsx` sem ciclos internos

## Contexto
`Toast.tsx` e `Markdown.tsx` são primitivos agnósticos de domínio atualmente isolados no diretório legado `components/common/`. `Toast.tsx` consome `Button`, `SmartLink` e `Text` de `../ui`, enquanto `Markdown.tsx` depende de bibliotecas externas pesadas (`react-markdown` e `remark-gfm`). Dentro de `components/ui/`, os 15 módulos atuais seguem nomeação em `kebab-case`, possuem 1 arquivo de teste por módulo e importam primitivos irmãos diretamente (ex.: `modal.tsx` importa de `./button`, `./form`, `./layout`, `./typography`).

## Decisão
Alocar `Toast` e `Markdown` em módulos dedicados (`frontend/src/components/ui/toast.tsx` e `frontend/src/components/ui/markdown.tsx`), reexportados por `frontend/src/components/ui/index.ts`. Em `ui/toast.tsx`, trocar o import de `../ui` por imports diretos de `./button` (`Button`, `SmartLink`) e `./typography` (`Text`).

## Consequências
- `components/ui/` mantém grafo de dependências interno acíclico e compatível com a convenção existente.
- `react-markdown` e `remark-gfm` permanecem isolados em `ui/markdown.tsx`, evitando regressão de tempo de execução nos testes unitários de `data-display.test.tsx` e demais primitivos.
- Todos os consumidores da aplicação e de `test/utils.tsx` passam a importar `Toast`, `ToastProvider`, `useToast` e `Markdown` do barrel único `components/ui`.

## Alternativas
- **Acoplar `Markdown` em `ui/data-display.tsx` e `Toast` em `ui/notice.tsx`**: reduziria o número de arquivos, mas misturaria dependências pesadas (`react-markdown`) em `data-display.tsx` e responsabilidades de contexto global (`ToastProvider`) em um componente puramente apresentacional (`Notice`).