# Feature Specification: Campo de busca de agentes

**Feature Branch**: `feature/e3a8e087-campo-de-busca-de-agentes`

**Created**: 2026-10-27

**Status**: Draft

**Input**: User description: "Campo de busca de agentes: Adicionar um campo de busca de agentes que realiza o filtro em memória"

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Filtrar agentes do projeto pelo texto digitado (Priority: P1)

Na tela de Agentes do projeto, o usuário digita um termo num campo de busca e a lista de agentes é reduzida imediatamente aos agentes que correspondem ao termo, sem nova consulta ao servidor e sem recarregar a página.

**Why this priority**: É o núcleo da funcionalidade. Projetos com muitos agentes cadastrados tornam difícil localizar um agente específico para editar ou excluir.

**Independent Test**: Com um projeto contendo vários agentes, digitar parte do nome de um deles no campo de busca e verificar que apenas os agentes correspondentes permanecem visíveis.

**Acceptance Scenarios**:

1. **Given** um projeto com os agentes "Revisor", "Implementador" e "Testador", **When** o usuário digita "rev", **Then** apenas "Revisor" é exibido.
2. **Given** um projeto com agentes cadastrados, **When** o usuário digita "REVISOR" ou "revisor", **Then** o resultado é o mesmo (busca não diferencia maiúsculas/minúsculas).
3. **Given** um agente chamado "Revisão", **When** o usuário digita "revisao", **Then** o agente é exibido (busca ignora acentos).
4. **Given** um termo digitado, **When** o usuário apaga o conteúdo do campo, **Then** a lista completa volta a ser exibida.
5. **Given** um termo digitado, **When** a lista é filtrada, **Then** nenhuma requisição adicional de listagem de agentes é feita para aplicar o filtro.

---

### User Story 2 - Buscar por descrição, skills e modelo (Priority: P2)

O usuário pode localizar um agente não apenas pelo nome, mas também por termos presentes na sua descrição, nas suas skills ou no modelo configurado.

**Why this priority**: Amplia a utilidade da busca quando o usuário lembra da função do agente, mas não do nome exato.

**Independent Test**: Digitar o nome de uma skill usada por apenas um agente e verificar que esse agente aparece na lista.

**Acceptance Scenarios**:

1. **Given** um agente com a skill "speckit-plan", **When** o usuário digita "plan", **Then** esse agente é exibido.
2. **Given** um agente cuja descrição contém "revisa pull requests", **When** o usuário digita "pull", **Then** esse agente é exibido.
3. **Given** um agente configurado com o modelo "sonnet", **When** o usuário digita "sonnet", **Then** esse agente é exibido.

---

### User Story 3 - Feedback quando nada corresponde (Priority: P3)

Quando nenhum agente corresponde ao termo, o usuário vê uma mensagem clara, distinta da mensagem de "nenhum agente cadastrado".

**Why this priority**: Evita confusão entre "o projeto não tem agentes" e "a busca não encontrou nada".

**Independent Test**: Digitar um termo inexistente e verificar a mensagem de nenhum resultado.

**Acceptance Scenarios**:

1. **Given** um projeto com agentes, **When** o usuário digita um termo que não corresponde a nenhum agente, **Then** é exibida a mensagem "Nenhum agente encontrado para "<termo>"".
2. **Given** um projeto sem agentes cadastrados, **When** o usuário abre a tela, **Then** continua sendo exibida a mensagem atual "Nenhum agente cadastrado ainda." e o campo de busca não é exibido.

---

### Edge Cases

- Termo contendo apenas espaços: tratado como vazio; a lista completa é exibida.
- Espaços no início/fim do termo são ignorados.
- Um agente é criado, editado ou excluído enquanto há um termo ativo: o filtro continua aplicado sobre a lista atualizada.
- Um agente editado deixa de corresponder ao termo: ele sai da lista filtrada após salvar.
- O usuário troca de projeto: o termo de busca é limpo.
- Mensagem de bloqueio de exclusão (agente usado em pipelines) continua sendo exibida no item correspondente quando ele está visível.

## Requirements *(mandatory)*

### Functional Requirements

- **FR-001**: A tela de Agentes do projeto MUST exibir um campo de busca acima da lista de agentes sempre que o projeto tiver ao menos um agente cadastrado.
- **FR-002**: O sistema MUST filtrar a lista de agentes a cada alteração do campo, usando somente os dados já carregados (sem nova consulta ao servidor).
- **FR-003**: Um agente MUST ser exibido quando o termo estiver contido em seu nome, descrição, modelo ou em qualquer uma de suas skills.
- **FR-004**: A comparação MUST ignorar diferenças de maiúsculas/minúsculas e de acentuação, e MUST desconsiderar espaços no início e no fim do termo.
- **FR-005**: Com o campo vazio (ou contendo apenas espaços), o sistema MUST exibir todos os agentes.
- **FR-006**: Quando nenhum agente corresponder ao termo, o sistema MUST exibir uma mensagem de "nenhum resultado" contendo o termo buscado.
- **FR-007**: O campo MUST ter rótulo acessível ("Buscar agentes") e texto de exemplo indicando os campos pesquisáveis.
- **FR-008**: O usuário MUST poder limpar o termo rapidamente (apagando o texto ou por uma ação de limpar no próprio campo).
- **FR-009**: As ações existentes por agente (editar, excluir, alerta de bloqueio de exclusão) e o botão "Novo agente" MUST continuar funcionando normalmente com o filtro ativo.
- **FR-010**: O termo de busca MUST ser reiniciado ao trocar de projeto; não precisa persistir entre visitas à tela.

### Key Entities

- **Agente**: Item do catálogo do projeto; campos pesquisáveis são nome, descrição, modelo e skills.
- **Termo de busca**: Texto livre, transitório, mantido apenas enquanto o usuário está na tela.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: A lista filtrada é atualizada de forma perceptivelmente instantânea (menos de 100 ms) após cada tecla, para catálogos de até 500 agentes.
- **SC-002**: Filtrar a lista não gera nenhuma requisição adicional ao servidor.
- **SC-003**: Um usuário localiza um agente específico num catálogo de 50+ agentes em menos de 5 segundos.
- **SC-004**: 100% dos cenários de aceitação acima são cobertos por testes automatizados.

## Assumptions

- A busca se aplica à tela de catálogo de Agentes do projeto (seção "Agentes"); seletores de agentes em pipelines de fases e colunas estão fora do escopo.
- O catálogo de agentes de um projeto é pequeno o suficiente para ser filtrado inteiramente em memória; não há paginação no servidor para essa listagem.
- Correspondência por "contém" (substring) é suficiente; busca difusa, ordenação por relevância e destaque do trecho encontrado estão fora do escopo.
- O prompt e o comando do agente não são pesquisáveis, para evitar correspondências ruidosas em textos longos.
- O termo de busca não é refletido na URL nem persistido.
