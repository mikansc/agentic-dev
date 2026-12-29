# ADR: Data router para bloquear navegação com alterações não salvas

## Contexto
O PRD exige confirmação antes de descartar alterações do modal de edição em qualquer saída, inclusive no **Voltar** do navegador que leva para a tela de origem, como o Kanban ou o Consumo. O app usa `<BrowserRouter>`, que é declarativo. Nesse modo o `useBlocker` não existe, e um `popstate` que troca de rota desmonta a página de Agentes antes de qualquer confirmação.

## Decisão
O app passa a usar `createBrowserRouter(createRoutesFromElements(<rotas atuais>))` com `<RouterProvider>`. O `AgentForm` usa `useBlocker` enquanto houver alterações não salvas, bloqueando navegações que tirem `agent` da URL ou saiam da rota. Os testes usam `createMemoryRouter` em `renderWithProviders`.

## Consequências
- O Voltar, os links internos e a troca de agente passam pela mesma guarda, e o confirmar ou cancelar usa `blocker.proceed()` / `blocker.reset()`.
- Cancelar mantém a URL e o histórico intactos.
- A estrutura de rotas e as URLs não mudam. Muda só a forma de montar o router.
- O utilitário de testes muda, e quem usa `MemoryRouter` direto precisa migrar se renderizar o `AgentForm`.
- Fica aberta a porta para guardar outras telas, como Pipelines, sem nova infraestrutura.

## Alternativas
- **Listener manual de `popstate` que empurra a URL de volta:** frágil, perde a entrada de Avançar e não pega a saída de rota.
- **Guardar só o fechamento dentro da página:** não atende `RF-11` quando o usuário chega de outra tela.
- **Ignorar o Voltar:** perda silenciosa de trabalho, contrariando `US-05`.