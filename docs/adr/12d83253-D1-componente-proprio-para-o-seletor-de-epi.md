# ADR: Componente próprio para o seletor de épico do Kanban

## Contexto
O quadro precisa de um seletor de épico com busca, no estilo do `ProjectSwitcher`. Hoje o comportamento de menu (abrir, fechar com Esc, clique fora e Tab, setas) está embutido no `ProjectSwitcher`, sem abstração reutilizável.

## Decisão
Criar `EpicFilterSelect` como componente próprio em `components/kanban/`, reproduzindo o padrão visual e de interação do `ProjectSwitcher`. Não extrair um dropdown genérico nesta entrega e não alterar o `ProjectSwitcher`.

## Consequências
- O PR fica restrito ao quadro Kanban, sem risco de regressão na navbar.
- Há duplicação de cerca de 80 linhas de lógica de menu entre os dois componentes.
- Uma correção de acessibilidade ou de teclado precisa ser aplicada nos dois lugares até haver uma extração futura.

## Alternativas
- **Extrair um `Dropdown` genérico** e fazer o `ProjectSwitcher` usá-lo. Rejeitada: amplia o escopo, e a navbar tem requisitos próprios de largura (`PROJECT_SWITCHER_WIDTH`) e de layout estreito.
- **Reusar o `ProjectSwitcher` por props.** Rejeitada: ele acopla projetos, recentes e "Visualizar todos", e teria de receber muitas props para virar genérico.