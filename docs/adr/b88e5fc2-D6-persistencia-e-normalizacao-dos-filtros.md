# ADR: Estado dos filtros de agentes na URL por UUID com filtragem reativa em memória

## Contexto
A tela **Propriedades → Agentes** precisa persistir no endereço do navegador os filtros ativos (tags selecionadas, modo `E`/`OU`, opção exclusiva `Sem tag`, busca textual e escopo), limpar os filtros ao trocar de projeto, responder imediatamente sem recarregar a página e lidar com segurança com links antigos, parâmetros conflitantes ou tags excluídas (`US-04`, `US-05`, `RF-11` a `RF-15`, `RNF-03`, `RNF-06`).

## Decisão
- Representar os filtros na URL com valores padrão omitidos: `q` (via `useDebouncedSearchParam('q', 300)`), `scope` (`project`|`global`), `tag` (UUID repetido por tag selecionada), `match` (`or` quando diferente do padrão `and`) e `untagged` (`1`), sempre gravados com `{ replace: true }` preservando parâmetros alheios.
- Referenciar tags na URL por `id` (`UUID`) em vez de nome, para que renomear uma tag (`RF-06`) não invalide links compartilhados.
- Normalizar conflitos priorizando `untagged=1` sobre `tag` e higienizar UUIDs ausentes após o carregamento de `queryKeys.agentTags`, removendo-os da URL e exibindo um `Notice` inline dispensável (`onDismiss`, `role='status'`) sem auto-fechamento por timer.
- Executar a filtragem sobre o cache carregado de `queryKeys.agents(projectId)` via `filterAgents` em memória.

## Consequências
- Resposta instantânea ao digitar, alternar `E`/`OU`, marcar `Sem tag` ou remover uma tag pelo atalho rápido (o item deixa a lista filtrada imediatamente).
- Links compartilhados sobrevivem a renomeações de tags e nunca prendem o usuário em lista vazia fantasma quando uma tag é excluída.
- Conformidade estrita com os gates `hooks/no-router-setter-in-timer-effect` e `hooks/no-identity-dep-reset`.

## Alternativas
- **Usar o nome da tag na URL (`?tag=backend`):** rejeitado porque renomear a tag no catálogo quebraria links salvos ou compartilhados anteriormente.
- **Consultar o servidor a cada alteração de filtro na UI:** rejeitado porque o catálogo de agentes do projeto já é carregado por completo em uma única lista não paginada.