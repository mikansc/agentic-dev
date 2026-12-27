# ADR: URL como única fonte do drawer de card (`?card=<chave>`)

## Contexto
O drawer (`LogViewer`) é estado local do `ProjectLayout` (`useState<TaskCard>`) e não tem endereço. O único link direto, `?card=<uuid>`, é tratado dentro do `Board`, com uma ref que impede reabrir após um refetch, e só funciona para cards do quadro carregado. Finalizados também precisa abrir o drawer e ter link (RF-18 a RF-23).

## Decisão
- O `ProjectLayout` hospeda um `CardDrawer` que lê o drawer de `?card=<chave>`.
- `openCard(card)` grava a chave com `replace` e guarda o card já carregado na página.
- Sem esse card, a chave é resolvida por `GET /projects/{id}/cards/by-key/{key}`.
- Chave inexistente mostra o toast “Card não encontrado” e limpa o parâmetro.
- Fechar remove só `card`, com `replace`.
- O link por UUID de `Board` e `BoardPage` é removido.

## Consequências
- Um único mecanismo para todas as páginas. Recarregar ou compartilhar a URL reabre o card, de qualquer quadro ou arquivado, sem trocar `?board=`.
- Não reabrir deixa de depender de ref, porque fechar apaga o parâmetro.
- Exige:
  - callbacks com identidade estável, porque o `onClose` é dependência do efeito do `LogViewer`;
  - que toda página que mexe na query altere os parâmetros atuais em vez de substituí-los (o fallback de quadro do `BoardPage` muda);
  - um callback do `LogViewer` para a chave nova de um card movido.
- Cards abertos por link que não estão nos caches de quadro não acompanham as atualizações do quadro.

## Alternativas
- Link tratado em cada página (o comportamento atual, estendido a Finalizados): lógica duplicada e proteção frágil por ref.
- Card inicial no cache do React Query: depende de `staleTime` e `gcTime` para não refazer a busca nem mostrar dado velho.
- Rota própria por card (`/cards/:key`): mudaria a página exibida, contra o RF-21.