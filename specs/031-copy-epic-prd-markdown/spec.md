# Feature Specification: Botão para copiar o markdown do PRD do épico

**Feature Branch**: `feature/d75d22f0-bot-o-para-copiar-markdown-dos-picos`

**Created**: 2026-11-03

**Status**: Draft

**Input**: User description: "Botão para copiar markdown dos épicos. Adicionar um botão para copiar o markdown de um PRD de épico, tanto na tela de épicos arquivados como na tela de épicos em andamento."

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Copiar o PRD de um épico em andamento (Priority: P1)

Uma pessoa usuária abre um épico em andamento (planejamento, refinamento técnico ou em execução), está na aba Produto vendo o PRD renderizado e quer levar o texto original em markdown para outro lugar (um documento, uma conversa com um agente, uma issue). Ela clica em "Copiar markdown" e o conteúdo bruto do PRD vai para a área de transferência, sem precisar entrar no modo de edição nem selecionar o texto à mão.

**Why this priority**: É o uso mais frequente: o PRD de épicos ativos é o que mais se compartilha e se reaproveita. Hoje só dá para pegar o markdown entrando no modo de edição, e isso só existe enquanto o épico está em planejamento.

**Independent Test**: Abrir um épico ativo com PRD, clicar no botão de copiar e colar num editor de texto: o conteúdo colado é idêntico ao markdown salvo do PRD.

**Acceptance Scenarios**:

1. **Given** um épico em andamento com PRD preenchido, **When** a pessoa abre a aba Produto, **Then** um botão "Copiar markdown" aparece junto ao PRD.
2. **Given** o botão visível, **When** a pessoa clica nele, **Then** o markdown bruto do PRD (com títulos, listas e formatação originais, não o texto renderizado) vai para a área de transferência.
3. **Given** a cópia deu certo, **When** o clique termina, **Then** a pessoa vê uma confirmação breve (ex.: o botão muda para "Copiado!") que some sozinha em poucos segundos.
4. **Given** um épico em qualquer status ativo (planejamento, técnico, aprovado/em execução), **When** a pessoa abre a aba Produto, **Then** o botão está disponível, mesmo quando o PRD não pode mais ser editado.
5. **Given** um épico em planejamento com o PRD em modo de edição, **When** a pessoa está editando, **Then** o botão de copiar não aparece (copia-se o conteúdo salvo, não o rascunho).

---

### User Story 2 - Copiar o PRD de um épico arquivado (Priority: P2)

Uma pessoa usuária abre um épico arquivado, que mostra o relatório final com a seção PRD, e quer recuperar o markdown original para reaproveitar num novo épico ou documentar a entrega. Ela clica em "Copiar markdown" na seção PRD do relatório e recebe o conteúdo bruto.

**Why this priority**: Menos frequente que o caso ativo, mas é o único jeito de reaproveitar o PRD de um épico arquivado, já que a tela é só leitura.

**Independent Test**: Abrir um épico arquivado com PRD, clicar no botão de copiar na seção PRD do relatório e colar num editor: o conteúdo é idêntico ao markdown do PRD.

**Acceptance Scenarios**:

1. **Given** um épico arquivado com PRD, **When** a pessoa abre a tela dele, **Then** a seção PRD do relatório mostra um botão "Copiar markdown".
2. **Given** o botão visível, **When** a pessoa clica nele, **Then** o markdown bruto do PRD vai para a área de transferência e uma confirmação breve aparece.

---

### Edge Cases

- **Épico sem PRD**: o botão não aparece (ou aparece desabilitado); a mensagem atual de "sem PRD" continua.
- **Falha ao copiar** (navegador nega acesso à área de transferência, contexto inseguro, permissão negada): a pessoa vê uma mensagem de erro clara dizendo que não deu para copiar; nada falha em silêncio.
- **Cliques repetidos**: cada clique copia de novo e reinicia a confirmação, sem empilhar avisos.
- **PRD atualizado por outra pessoa enquanto a tela está aberta**: a cópia usa o conteúdo mais recente exibido na tela.
- **PRD muito longo**: copiado inteiro, sem truncar.

## Requirements *(mandatory)*

### Functional Requirements

- **FR-001**: A aba Produto de um épico não arquivado MUST exibir um botão para copiar o markdown do PRD sempre que o épico tiver PRD, em qualquer status.
- **FR-002**: A seção PRD do relatório de um épico arquivado MUST exibir um botão para copiar o markdown do PRD sempre que o épico tiver PRD.
- **FR-003**: Ao acionar o botão, o sistema MUST colocar na área de transferência o markdown bruto do PRD, exatamente como está salvo (sem renderizar nem alterar espaços e quebras de linha).
- **FR-004**: O sistema MUST mostrar uma confirmação visual de sucesso após a cópia, que some sozinha em cerca de 2 segundos.
- **FR-005**: O sistema MUST mostrar uma mensagem de erro compreensível quando a cópia falhar.
- **FR-006**: O botão MUST NOT aparecer quando o épico não tiver PRD.
- **FR-007**: Na aba Produto, o botão MUST NOT aparecer enquanto o PRD estiver em modo de edição.
- **FR-008**: O botão MUST ter um rótulo acessível (ex.: "Copiar markdown do PRD") e ser acionável pelo teclado.
- **FR-009**: O botão de copiar MUST ter a mesma aparência e o mesmo comportamento nas duas telas (épico em andamento e épico arquivado).

### Key Entities

- **Épico**: unidade de trabalho de uma ideia; tem o PRD (texto em markdown), um status (planejamento, técnico, aprovado/em execução) e pode estar arquivado.
- **PRD**: documento de produto do épico, guardado como markdown. É o conteúdo copiado.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: A pessoa copia o PRD completo de um épico com 1 clique, a partir da tela do épico, tanto ativo quanto arquivado.
- **SC-002**: Em 100% dos testes, o conteúdo colado é idêntico, caractere por caractere, ao markdown salvo do PRD.
- **SC-003**: A confirmação de sucesso ou a mensagem de erro aparece em menos de 1 segundo após o clique.
- **SC-004**: Ninguém precisa mais entrar no modo de edição nem selecionar texto à mão para obter o markdown do PRD.

## Assumptions

- "Tela de épicos em andamento" é a aba Produto da página do épico (onde o PRD é exibido); "tela de épicos arquivados" é o relatório final mostrado ao abrir um épico arquivado, que já tem uma seção PRD.
- O botão fica na página de detalhe de cada épico, não na listagem de épicos (a listagem não mostra o PRD).
- Copia-se só o PRD; o épico técnico (resumo e decisões) fica fora deste escopo.
- O conteúdo copiado é o PRD já carregado na tela; nenhuma informação nova precisa ser buscada ou guardada.
- Qualquer pessoa que consegue ver o épico pode copiar o PRD; não há permissão nova.
- Usa-se o mecanismo de área de transferência do navegador, como em outros pontos do app que já copiam texto (ex.: token do runner).
