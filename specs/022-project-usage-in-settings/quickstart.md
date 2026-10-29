# Quickstart: validar o Consumo em Propriedades

## Pré-requisitos

- Ambiente da plataforma rodando (backend + frontend), como no README.
- Dois projetos (A e B) com runs de agentes já registradas no consumo (feature 020), de preferência com agentes diferentes.

## Testes automatizados

```bash
cd frontend
npm run typecheck
npm test -- src/routes src/pages/SettingsPage src/components/usage src/components/layout/Sidebar
cd ../backend
uv run pytest tests/test_usage_summary.py   # deve continuar passando sem mudanças
```

Esperado: todos verdes; nenhum teste referencia mais `UsagePage`, `UsageSidebar` ou `usagePath`.

## Cenários manuais

Rotas e comportamento detalhados em [contracts/ui-routes.md](contracts/ui-routes.md).

1. **Abas (US1)**: abrir o projeto A → Propriedades. Ver abas "Geral" (selecionada, formulário igual ao de antes) e
   "Consumo". Clicar em Consumo: endereço `/projects/<A>/settings/usage`, indicadores/gráfico/tabelas só do projeto A,
   sem filtro "Projeto", filtro de agente só com agentes de A; barra lateral do projeto visível e Propriedades destacado.
2. **Mesmos números (SC-003)**: antes do deploy, anotar os totais de `/usage?project=<A>` para um período; depois,
   conferir que a aba Consumo de A mostra os mesmos totais para o mesmo período.
3. **Edição preservada**: na aba Geral, alterar o nome sem salvar; ir para Consumo e voltar para Geral — a alteração
   continua no campo.
4. **Endereço (US3)**: em Consumo, escolher "Intervalo personalizado" e recarregar — aba e filtros mantidos. Voltar do
   navegador — volta para a aba Geral.
5. **Troca de projeto**: na aba Consumo de A, escolher B no seletor da navbar — cai em `/projects/<B>/settings/usage`
   com os números de B.
6. **Barra lateral (US2)**: em qualquer página do projeto, os itens são Kanban, Discover, Entregas, Pipelines,
   Agentes, Propriedades — sem "Consumo".
7. **Links antigos**:
   - `/usage?project=<B>&period=7d` → `/projects/<B>/settings/usage?period=7d`;
   - `/usage` (com A como projeto recente) → `/projects/<A>/settings/usage`;
   - `/usage?project=inexistente` → aba Consumo do projeto recente;
   - sem projetos cadastrados, `/usage` → página inicial.
8. **Aba desconhecida**: `/projects/<A>/settings/xyz` → `/projects/<A>/settings`.
9. **Detalhe do card**: abrir um card com runs — o consumo no detalhe continua igual (FR-010).
