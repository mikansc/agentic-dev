# ADR: Notice onDismiss

## Contexto
O BoardPage monta à mão um aviso com botão de fechar, e o Notice já tem slot de ação. Não existe descarte padronizado nem nome acessível reutilizável.

## Decisão
Adicionar `onDismiss` e `dismissLabel` ao `Notice`, com botão de fechar acessível renderizado junto da ação. Preservar os papéis ARIA e os tons existentes; não criar `primary`.

## Consequências
O aviso do Board usa o tom `warning` e continua sendo anunciado como `status`; o botão tem nome em pt-BR e foco visível. O espaçamento vertical passa a depender do contêiner da página.

## Alternativas
- Passar um `Button` ghost como `action`: cada página repetiria o nome e o foco; rejeitado.
- Criar tom `primary`: viola a Cobalt Focus Rule; rejeitado.
- Remover o aviso ao navegar sem botão: piora acessibilidade; rejeitado.