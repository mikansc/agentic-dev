# Quickstart: validar a nova navegação do frontend

Contratos: [ui-routes.md](contracts/ui-routes.md) e [spa-fallback.md](contracts/spa-fallback.md). Modelo: [data-model.md](data-model.md).

## Pré-requisitos

- Backend e frontend rodando como no [README](../../README.md) (frontend em `http://localhost:5173`).
- Dependência nova instalada:

```bash
cd frontend && npm install
```

- Pelo menos 7 projetos cadastrados (para exercitar o limite de 5 recentes) e um runner que possa ser ligado e desligado.

## Testes automatizados

```bash
cd frontend && npm test && npm run typecheck
```

```bash
cd backend && uv run pytest tests/test_hosting.py && uv run mypy app
```

Os testes devem cobrir, no mínimo:

| Área | Cenário | Esperado |
|---|---|---|
| Rotas | `/` com histórico de recentes | redireciona para `/projects/<mais recente>/board` |
| Rotas | `/` sem histórico | redireciona para o primeiro projeto |
| Rotas | `/projects/<id>/xyz` | redireciona para `board` |
| Rotas | `/projects/<id-inexistente>/board` | "Projeto não encontrado"; ID sai dos recentes |
| Rotas | `/projects/<id>/pipelines/columns` aberto direto | aba "Colunas do Kanban" selecionada |
| Seletor | 6 projetos acessados | dropdown com 5, do mais recente ao mais antigo, mais "Visualizar todos" |
| Seletor | Esc / clique fora | fecha sem trocar de projeto |
| Seletor | troca estando em `deliveries/archive` | novo projeto em `deliveries/archive` |
| Modal | busca `"agil"` com projeto "Ágil" | projeto aparece |
| Modal | busca sem resultado | mensagem "Nenhum projeto corresponde à busca." |
| Criação | sucesso pela navbar e pela modal | vai para `/projects/<novo>/runner` com token visível; URL sem token |
| Runner | `RUNNER_STATUS online=false → true` | botão muda de "Runner offline" para "Runner online" sem recarregar |
| Sidebar | recolher | itens só com ícone, `title` e `aria-label` com o nome; preferência gravada |
| Sidebar | `localStorage` lançando exceção | app funciona, sem persistir |
| Pipelines | editar em "Fases", trocar para "Colunas", voltar | rascunho preservado; salvar grava as duas abas |
| Hosting | deep link com app servido pelo backend | `index.html`; asset/API inexistente continua 404 |

## Validação manual (dev)

1. Abra `http://localhost:5173/`. Você deve cair em `/projects/<id>/board`, ver a navbar com o seletor, "Novo projeto", o botão de status do runner e o indicador "Tempo real", e a sidebar com Kanban, Entregas, Pipelines e Agentes (sem Runner).
2. Acesse 6 projetos diferentes pelo seletor ou pela modal. Abra o seletor e confira que os 5 últimos aparecem em ordem, seguidos de "Visualizar todos".
3. Clique em "Visualizar todos", busque por parte de um nome (com e sem acento), abra um projeto da tabela e confira que a seção atual foi mantida.
4. Vá para Entregas → aba "Arquivo". Recarregue (⌘R): a mesma aba continua selecionada. Use voltar/avançar do navegador entre páginas.
5. Em Pipelines, mude um passo em "Fases da entrega", troque para "Colunas do Kanban" e volte. A alteração deve continuar lá. Salve.
6. Recolha a sidebar. O conteúdo deve se alargar (≥ 150 px), e ao passar o mouse nos ícones aparece o tooltip nativo. Recarregue: a sidebar continua recolhida.
7. Pare o runner local. Em até ~3 s o botão da navbar indica "Runner offline". Clique nele: abre `/projects/<id>/runner`.
8. Crie um projeto pelo botão da navbar. Você vai para a página do runner com o token visível, e o token não aparece na URL. Volte e avance no histórico: o token não reaparece.
9. Abra `/projects/00000000-0000-0000-0000-000000000000/board`. Aparece "Projeto não encontrado", com acesso ao seletor e à lista.
10. Com o DevTools em 375 px de largura: a sidebar começa recolhida, e não há rolagem horizontal.

## Validação do deep link em produção (imagem Docker)

Com o PostgreSQL do `docker-compose.yml` no ar:

```bash
docker build -f deploy/Dockerfile -t agentic-dev . && docker run --rm -p 8000:8000 -e AGENTIC_DATABASE_URL=postgresql+asyncpg://agentic:agentic@host.docker.internal:5432/agentic_dev agentic-dev
```

Abra `http://localhost:8000/projects/<id>/deliveries/archive` direto (ou recarregue nessa página). A aplicação deve carregar nessa página, e não um 404.
