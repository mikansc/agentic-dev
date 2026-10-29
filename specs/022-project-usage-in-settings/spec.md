# Feature Specification: Consumo dentro das Propriedades do projeto

**Feature Branch**: `feature/4ba8dd67-tela-de-consumo-dentro-de-propriedades-d`

**Created**: 2026-10-29

**Status**: Draft

**Input**: User description: "Tela de consumo dentro de propriedades do projeto: Mover a tela de consumo para dentro das propriedades do projeto."

---

## Contexto atual

A feature 020 criou a página **Consumo** (tokens e custo estimado das execuções do Claude). Hoje ela:

- aparece como um item próprio na barra lateral do projeto, logo antes de **Propriedades**;
- ao ser aberta, sai do contexto do projeto: troca a barra lateral por uma barra própria ("Voltar ao dashboard" + "Consumo") e tem um endereço global, fora do projeto;
- chega pré-filtrada pelo projeto de onde o usuário veio, mas permite trocar o filtro para outro projeto ou para "todos".

A página **Propriedades** do projeto mostra só o formulário de configuração do projeto, sem abas.

O pedido é mover o consumo para dentro das Propriedades do projeto: ele passa a ser uma parte das Propriedades, sempre no contexto do projeto atual, e deixa de ser um item separado da navegação.

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Ver o consumo do projeto nas Propriedades (Priority: P1)

Dentro de um projeto, o usuário abre **Propriedades** e encontra duas abas: **Geral** (o formulário atual do projeto, aberta por padrão) e **Consumo**. Na aba Consumo vê o mesmo painel de hoje (indicadores, gráfico, tabela por agente, quebra por modelo, avisos e estado vazio), já restrito ao projeto atual. A barra lateral do projeto continua visível e o item **Propriedades** continua destacado.

**Why this priority**: É o próprio pedido: o consumo passa a viver dentro das Propriedades, sem tirar o usuário do projeto.

**Independent Test**: Executar agentes em dois projetos, abrir Propriedades → Consumo no projeto A e conferir que os números são só do projeto A e que a barra lateral do projeto continua na tela.

**Acceptance Scenarios**:

1. **Given** um projeto aberto, **When** o usuário clica em Propriedades, **Then** vê as abas "Geral" e "Consumo", com "Geral" selecionada e o formulário do projeto exibido como hoje.
2. **Given** a página Propriedades, **When** o usuário seleciona a aba Consumo, **Then** vê os indicadores, o gráfico, a tabela por agente e a quebra por modelo considerando apenas as runs do projeto atual.
3. **Given** a aba Consumo aberta, **When** o usuário olha a navegação, **Then** a barra lateral do projeto continua exibida, com Propriedades destacado, e o seletor de projeto da barra superior continua mostrando o projeto atual.
4. **Given** a aba Consumo, **When** o usuário vê os filtros, **Then** não há filtro de projeto; o filtro de agente lista apenas agentes do projeto atual; os filtros de período, origem e status funcionam como hoje.
5. **Given** um projeto sem runs no período, **When** o usuário abre a aba Consumo, **Then** vê o estado vazio, como hoje.

---

### User Story 2 - Navegação sem o item Consumo separado (Priority: P1)

A barra lateral do projeto deixa de ter o item **Consumo**. A página global de consumo, com sua barra lateral própria, deixa de existir.

**Why this priority**: "Mover" implica remover o ponto de entrada antigo; manter os dois deixaria duas telas para a mesma informação.

**Independent Test**: Abrir qualquer projeto e conferir que a barra lateral não tem o item Consumo e que o consumo só é alcançado por Propriedades.

**Acceptance Scenarios**:

1. **Given** qualquer projeto aberto, **When** o usuário vê a barra lateral, **Then** os itens são os de antes desta feature menos "Consumo", com Propriedades por último.
2. **Given** um link ou favorito antigo para a página global de consumo, **When** o usuário o abre, **Then** é levado à aba Consumo das Propriedades do projeto que estava selecionado (ou do projeto informado no link antigo, se houver); sem nenhum projeto disponível, vai para a página inicial.

---

### User Story 3 - Abrir a aba Consumo por endereço direto (Priority: P2)

A aba selecionada faz parte do endereço da página, como já acontece nas abas de Entregas e Pipelines. O usuário pode copiar o endereço da aba Consumo, recarregar a página ou usar voltar/avançar do navegador e cair na mesma aba. Os filtros escolhidos na aba Consumo também ficam no endereço, como hoje.

**Why this priority**: Conveniência e consistência com as outras páginas com abas; o valor principal já é entregue pelas US1 e US2.

**Independent Test**: Abrir a aba Consumo com um período customizado, recarregar a página e conferir que a aba e os filtros se mantêm.

**Acceptance Scenarios**:

1. **Given** a aba Consumo aberta, **When** o usuário recarrega a página, **Then** a aba Consumo continua selecionada com os mesmos filtros.
2. **Given** o usuário passou da aba Geral para Consumo, **When** usa o voltar do navegador, **Then** volta para a aba Geral.
3. **Given** a aba Consumo de um projeto, **When** o usuário troca de projeto pelo seletor da barra superior, **Then** cai na aba Consumo das Propriedades do novo projeto, com os números do novo projeto.

---

### Edge Cases

- **Alterações não salvas na aba Geral**: trocar para a aba Consumo segue o mesmo comportamento que as outras páginas com abas já adotam para edições pendentes (as abas não descartam o formulário em edição só por trocar de aba).
- **Endereço com aba desconhecida** dentro de Propriedades: abre a aba Geral.
- **Link antigo com filtros** (período, agente, origem, status) para a página global: os filtros compatíveis são preservados na aba Consumo; o filtro de projeto é usado só para escolher o projeto de destino.
- **Agente excluído do projeto**: continua aparecendo na tabela e no filtro com a marca "(excluído)", como hoje.
- **Projeto sem nenhuma run com consumo registrado**: mostra a mensagem de que a coleta começa nas próximas execuções, como hoje.

## Requirements *(mandatory)*

### Functional Requirements

- **FR-001**: A página Propriedades do projeto MUST ter duas abas: "Geral" (padrão), com o formulário atual do projeto sem mudanças, e "Consumo".
- **FR-002**: A aba Consumo MUST exibir o mesmo conteúdo da página Consumo atual (indicadores, gráfico temporal, tabela por agente com expansão por versão, quebra por modelo, data de início dos dados, aviso de runs sem dados e estado vazio), restrito sempre ao projeto atual.
- **FR-003**: A aba Consumo MUST NOT oferecer filtro de projeto; os demais filtros (período, agente, origem, status) MUST continuar disponíveis com os mesmos padrões de hoje, e o filtro de agente MUST listar apenas agentes do projeto atual.
- **FR-004**: Ao exibir a aba Consumo, a barra lateral e a barra superior MUST permanecer as do projeto, com o item Propriedades destacado.
- **FR-005**: A barra lateral do projeto MUST NOT ter mais o item "Consumo".
- **FR-006**: A página global de consumo e sua barra lateral própria MUST deixar de existir; endereços antigos dela MUST redirecionar para a aba Consumo das Propriedades do projeto informado no endereço ou, na falta dele, do projeto selecionado; sem projeto disponível, para a página inicial.
- **FR-007**: A aba selecionada MUST fazer parte do endereço da página, de modo que recarregar, compartilhar o endereço ou usar voltar/avançar mantenha a aba; os filtros da aba Consumo MUST continuar no endereço, como hoje.
- **FR-008**: Trocar de projeto pelo seletor da barra superior estando na aba Consumo MUST levar à aba Consumo do novo projeto.
- **FR-009**: Quem já pode ver as Propriedades do projeto MUST poder ver a aba Consumo; nenhuma permissão nova é criada.
- **FR-010**: A exibição de consumo no detalhe do card (feature 020, US3) MUST continuar como está.
- **FR-011**: Coleta e cálculo do consumo MUST NOT mudar: os números mostrados para um projeto MUST ser iguais aos que a página global mostrava com o filtro desse projeto.

### Key Entities

- **Propriedades do projeto** (existente): área de configuração de um projeto. Passa a ser organizada em abas (Geral, Consumo).
- **Agregado de consumo** (existente, derivado): soma das runs por período, agente, versão, modelo ou dia, agora sempre de um único projeto.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: A partir de qualquer página de um projeto, o usuário chega ao consumo desse projeto em no máximo 2 cliques (Propriedades → Consumo).
- **SC-002**: Em 100% das visitas à aba Consumo, a barra lateral do projeto permanece visível e os números consideram apenas o projeto atual.
- **SC-003**: Para o mesmo período e filtros, os totais da aba Consumo de um projeto batem exatamente com os que a página global mostrava filtrada por esse projeto.
- **SC-004**: 100% dos links antigos para a página global de consumo levam a uma tela válida (aba Consumo de um projeto ou página inicial), sem página de erro.
- **SC-005**: Um usuário consegue responder "qual agente mais gastou neste mês neste projeto?" em menos de 30 segundos a partir do Kanban do projeto.

## Assumptions

- "Mover" significa substituir o ponto de entrada atual: não haverá mais visão de consumo somando todos os projetos. Se essa visão for necessária no futuro, será outra feature (por exemplo, na área de Configurações da conta).
- As abas de Propriedades seguem o mesmo padrão visual e de navegação já usado nas abas de Entregas e Pipelines.
- Os componentes do painel de consumo da feature 020 são reaproveitados; não há mudança no backend além do que for necessário para restringir ao projeto (o filtro por projeto já existe).
- Todo usuário autenticado continua vendo todos os projetos, então não há impacto de permissão.
- A aba Geral mantém exatamente o comportamento atual do formulário de propriedades.
