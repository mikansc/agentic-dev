# ADR-0004: Roteamento no frontend e fallback de SPA no servidor

**Status**: Aceito | **Data**: 2026-10-25 | **Feature**: `005-frontend-navigation-refactor`

## Contexto

O frontend é uma SPA sem roteador: as seções do projeto são abas controladas por `useState`, e recarregar a página perde o contexto. O spec 005 exige endereço próprio por página e por aba interna, histórico do navegador e links diretos. Em produção, o backend serve o build com `StaticFiles(html=True)`, que devolve 404 para qualquer caminho que não seja um arquivo real.

A constituição fixa React 19 + TypeScript + styled-components no frontend e pede ADR para mudanças estruturais na stack.

## Decisão

1. Adotar **`react-router` 8.x em modo declarativo** (`BrowserRouter`, `Routes`, `NavLink`, `useParams`, `useNavigate`) como roteador do frontend. Não adotar o modo framework (loaders, SSR, plugin Vite); o React Query continua sendo a camada de dados.
2. Usar **URLs de caminho** (`/projects/:projectId/<seção>/:tab?`), e não hash.
3. No backend, servir o build com **`SpaStaticFiles`**, que devolve `index.html` para `GET`/`HEAD` de caminhos sem arquivo, sem extensão e fora de `api/`, `ws/`, `health`, `docs`, `redoc` e `openapi.json`. Todo o resto mantém o 404 atual.

## Consequências

- **Positivas**:
  - Links compartilháveis e recarregamento estável.
  - `aria-current` automático na navegação.
  - Testes de rota com `MemoryRouter`.
  - Uma única biblioteca conhecida no lugar de um roteador próprio.
- **Negativas**:
  - Uma dependência a mais no frontend, que precisa acompanhar majors.
  - O backend passa a conhecer a convenção de caminhos da SPA (lista de prefixos reservados), coberta por testes em `test_hosting.py`.
- **Plano B**: se o fallback no servidor for indesejado, trocar `BrowserRouter` por `HashRouter`. Nenhuma outra parte do frontend muda, e o backend volta ao `StaticFiles` original.

## Alternativas consideradas

Roteador próprio sobre a History API, TanStack Router, `HashRouter` e rota catch-all no FastAPI. Detalhes em [research.md](research.md) (R1, R2).
