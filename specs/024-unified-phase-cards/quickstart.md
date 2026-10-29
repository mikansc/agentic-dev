# Quickstart: validar os cards unificados de fase

Referências: [ui-phases-tab.md](contracts/ui-phases-tab.md), [data-model.md](data-model.md), [research.md](research.md).

## Pré-requisitos

```bash
docker compose up -d db
cd backend && uv run uvicorn app.main:app --reload     # :8000 (sem migração nova)
cd frontend && npm run dev                              # :5173
```

Use um projeto com pelo menos dois agentes no catálogo e **nenhuma** entrega ativa.

## Testes automatizados

```bash
cd frontend && npm test -- src/components/settings && npm run typecheck
```

Esperado: tudo verde, incluindo `PipelineSettings.test.tsx` sem alterações.

## Cenários manuais

| # | Passos | Resultado esperado |
|---|---|---|
| 1 | Abrir Pipelines → "Fases da entrega" | Um painel só. Texto unificado. Um card por fase com título, descrição e passos. Nenhuma grade de agentes abaixo. |
| 2 | Muitas fases / janela estreita | Os cards ficam numa linha com rolagem horizontal, com 320px cada, alinhados pelo topo e com alturas diferentes. |
| 3 | Lápis num card → mudar título e descrição → Salvar | O próprio card é atualizado, com "Salvando…" e depois "Salvo". |
| 4 | No mesmo card: "+ Passo", trocar agente, encadear, arrastar passo, remover passo | Cada ação é salva. A ordem das fases não muda. |
| 5 | Arrastar a alça de uma fase livre para a 1ª posição (mouse e teclado) | O card inteiro, com os passos, muda de lugar e é salvo. Não há alvo depois das fixas. |
| 6 | Ver os cards "Lista de Tarefas" e "Execução" | Os dois têm cadeado e lápis, sem alça e sem ⋯. Tarefas aceita passos. Execução mostra o aviso, e o botão leva a "Colunas do Kanban". |
| 7 | "Adicionar fase" | Um card novo antes de "Lista de Tarefas", com os passos desabilitados até salvar. |
| 8 | ⋯ → Remover numa fase com passos | O diálogo mostra a contagem e, ao confirmar, o card some. |
| 9 | Projeto sem agentes | Aviso único no topo. Os cards aparecem e o "+ Passo" fica desabilitado em todos. |
| 10 | Projeto com entrega ativa | Aviso de travamento. "Adicionar fase", alças e ⋯ desabilitados. Lápis e passos funcionando. |
| 11 | Recarregar a página | Tudo de 3 a 8 persistiu. |
| 12 | Aba "Colunas do Kanban" | Igual a antes: boxes por coluna, Auto-advance e "Salvar pipeline". |
