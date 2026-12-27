# User Stories do Agentic Dev

Catálogo completo das User Stories do **Agentic Dev**, derivado da análise do código-fonte (`backend/`, `frontend/`, `runner/`, `mcp-server/`), das especificações em [`specs/`](../../specs/), das decisões arquiteturais em [`docs/adr/`](../adr/) e alinhado aos casos de uso em [`docs/use-cases/`](../use-cases/README.md).

---

## Personas de Referência

- **Administrador da Instância (`admin`):** Usuário com todas as permissões administrativas (`users.manage`, `settings.manage`, `epic.delete`). Gerencia lista fechada de usuários, auditoria de acessos, configurações globais, perfis de provedor cifrados, catálogo de modelos/harnesses e exclusão definitiva de épicos.
- **Membro / Pessoa Desenvolvedora (`member`):** Usuário autenticado que cria e configura projetos, opera quadros Kanban, conduz conversas de Discover e Refinamento Técnico, aprova PRDs e decisões, acompanha consumo e opera tokens pessoais (`read`/`write`/`runner`).
- **Operador de Local Runner:** Usuário (administrador ou membro) executando o daemon `agentic-runner` em estação macOS/Linux conectado via WebSocket reverso para clonar repositórios, gerenciar worktrees isoladas e rodar agentes CLI localmente.
- **Desenvolvedor via Assistente Externo (Cliente MCP):** Usuário ou assistente de IA (Claude Code, Cursor, Claude Desktop) operando fluxos do Agentic Dev por `stdio` ou endpoint HTTP remoto `/mcp` autenticado por token pessoal.

## Convenção de Prioridades

- **P1 (Essencial / MVP):** Capacidade central ou pré-requisito crítico de segurança, orquestração e entrega ponta a ponta.
- **P2 (Importante):** Capacidade operacional relevante para governança, produtividade, recuperação ou escala do fluxo.
- **P3 (Complementar):** Melhoria de ergonomia, higiene ou automação acessória.

---

## Template Padrão de User Story

Todos os arquivos `USXXX - <Nome>.md` deste diretório seguem exatamente a estrutura abaixo:

```markdown
# USXXX - Título da User Story

## 1. Identificação e Enquadramento
- **ID:** USXXX
- **Épico / Domínio:** <Nome do Domínio>
- **Prioridade:** <P1 | P2 | P3>
- **Superfícies:** <Interface Web, API REST, CLI Runner, Servidor MCP, WebSocket>
- **Casos de Uso Relacionados:** [<UCXXX>](../use-cases/UCXXX%20-%20....md)

## 2. História de Usuário
> **Como** <persona / papel específico no Agentic Dev>,
> **Quero** <capacidade ou objetivo operacional>,
> **Para que** <valor de negócio, segurança ou ganho concreto>.

## 3. Contexto e Motivação
- <Problema resolvido, motivação de produto e decisões históricas associadas>

## 4. Critérios de Aceitação (Dado / Quando / Então)
### CA01 - <Cenário principal>
- **Dado** <pré-condição observável>
- **Quando** <ação ou estímulo>
- **Então** <comportamento esperado e evidência visível>

## 5. Regras e Restrições de Negócio
- **RN01:** <Regra, permissão ou invariante verificado no sistema>

## 6. Cenários de Borda e Segurança
- **CB01 - <Caso de borda ou falha>:** <Tratamento seguro e resposta ao usuário>

## 7. Definição de Pronto e Evidências de Referência
- **Critérios de Verificação:** <Pontos observáveis que validam a entrega>
- **Referências no Código:** <Caminhos no repositório>
- **Specs e ADRs Associados:** <Referências>
```

---

## Índice de User Stories

### Autenticação, Usuários, Tokens e Configurações da Instância
| ID | User Story | Prioridade | Casos de Uso | Arquivo |
|---|---|---|---|---|
| US001 | Autenticar na Instância via GitHub OAuth | P1 | UC001 | [US001 - Autenticar na Instancia via GitHub OAuth.md](./US001%20-%20Autenticar%20na%20Instancia%20via%20GitHub%20OAuth.md) |
| US002 | Autenticar com Simulador Local do GitHub em Desenvolvimento | P1 | UC001 | [US002 - Autenticar com Simulador Local do GitHub em Desenvolvimento.md](./US002%20-%20Autenticar%20com%20Simulador%20Local%20do%20GitHub%20em%20Desenvolvimento.md) |
| US003 | Encerrar Sessão de Acesso com Segurança | P1 | UC002 | [US003 - Encerrar Sessao de Acesso com Seguranca.md](./US003%20-%20Encerrar%20Sessao%20de%20Acesso%20com%20Seguranca.md) |
| US004 | Gerenciar Lista Fechada de Usuários e Papéis da Instância | P1 | UC003 | [US004 - Gerenciar Lista Fechada de Usuarios e Papeis da Instancia.md](./US004%20-%20Gerenciar%20Lista%20Fechada%20de%20Usuarios%20e%20Papeis%20da%20Instancia.md) |
| US005 | Consultar Trilha de Auditoria de Acessos e Segurança | P2 | UC004 | [US005 - Consultar Trilha de Auditoria de Acessos e Seguranca.md](./US005%20-%20Consultar%20Trilha%20de%20Auditoria%20de%20Acessos%20e%20Seguranca.md) |
| US006 | Gerenciar Tokens de Acesso Pessoais por Escopo | P1 | UC005 | [US006 - Gerenciar Tokens de Acesso Pessoais por Escopo.md](./US006%20-%20Gerenciar%20Tokens%20de%20Acesso%20Pessoais%20por%20Escopo.md) |
| US042 | Configurar Token Pessoal do GitHub para Criar Repositórios | P1 | UC040 | [US042 - Configurar Token Pessoal do GitHub para Criar Repositorios.md](./US042%20-%20Configurar%20Token%20Pessoal%20do%20GitHub%20para%20Criar%20Repositorios.md) |
| US007 | Configurar Parâmetros Globais e Endpoint MCP da Instância | P1 | UC006 | [US007 - Configurar Parametros Globais e Endpoint MCP da Instancia.md](./US007%20-%20Configurar%20Parametros%20Globais%20e%20Endpoint%20MCP%20da%20Instancia.md) |
| US008 | Cadastrar Perfis de Provedor de IA com Credenciais Cifradas | P2 | UC007 | [US008 - Cadastrar Perfis de Provedor de IA com Credenciais Cifradas.md](./US008%20-%20Cadastrar%20Perfis%20de%20Provedor%20de%20IA%20com%20Credenciais%20Cifradas.md) |
| US009 | Gerenciar Catálogo Central de Modelos e Harnesses CLI | P1 | UC008 | [US009 - Gerenciar Catalogo Central de Modelos e Harnesses CLI.md](./US009%20-%20Gerenciar%20Catalogo%20Central%20de%20Modelos%20e%20Harnesses%20CLI.md) |
| US010 | Testar Extração Estruturada de Modelos em Produção | P2 | UC009 | [US010 - Testar Extracao Estruturada de Modelos em Producao.md](./US010%20-%20Testar%20Extracao%20Estruturada%20de%20Modelos%20em%20Producao.md) |

### Portfólio, Projetos, Pipelines e Agentes
| ID | User Story | Prioridade | Casos de Uso | Arquivo |
|---|---|---|---|---|
| US011 | Monitorar Frota e Acelerar Navegação via Shell e Paleta de Comandos | P1 | UC010 | [US011 - Monitorar Frota e Acelerar Navegacao via Shell e Paleta de Comandos.md](./US011%20-%20Monitorar%20Frota%20e%20Acelerar%20Navegacao%20via%20Shell%20e%20Paleta%20de%20Comandos.md) |
| US012 | Criar Projeto Vinculado a Repositório GitHub | P1 | UC011 | [US012 - Criar Projeto Vinculado a Repositorio GitHub.md](./US012%20-%20Criar%20Projeto%20Vinculado%20a%20Repositorio%20GitHub.md) |
| US013 | Editar Propriedades do Projeto e Tratar Repositório Sem Acesso | P1 | UC012 | [US013 - Editar Propriedades do Projeto e Tratar Repositorio Sem Acesso.md](./US013%20-%20Editar%20Propriedades%20do%20Projeto%20e%20Tratar%20Repositorio%20Sem%20Acesso.md) |
| US014 | Configurar Pipelines de Estágios do Projeto com Salvamento Automático | P1 | UC012 | [US014 - Configurar Pipelines de Estagios do Projeto com Salvamento Automatico.md](./US014%20-%20Configurar%20Pipelines%20de%20Estagios%20do%20Projeto%20com%20Salvamento%20Automatico.md) |
| US015 | Gerenciar Catálogo de Agentes do Projeto com Isolamento de Escrita | P1 | UC013 | [US015 - Gerenciar Catalogo de Agentes do Projeto com Isolamento de Escrita.md](./US015%20-%20Gerenciar%20Catalogo%20de%20Agentes%20do%20Projeto%20com%20Isolamento%20de%20Escrita.md) |
| US040 | Gerenciar Catálogo Global de Templates de Repositório | P2 | UC038 | [US040 - Gerenciar Catalogo Global de Templates de Repositorio.md](./US040%20-%20Gerenciar%20Catalogo%20Global%20de%20Templates%20de%20Repositorio.md) |
| US041 | Criar Repositório e Projeto a partir de Template | P1 | UC039 | [US041 - Criar Repositorio e Projeto a partir de Template.md](./US041%20-%20Criar%20Repositorio%20e%20Projeto%20a%20partir%20de%20Template.md) |

### Discover de Ideias e PRD
| ID | User Story | Prioridade | Casos de Uso | Arquivo |
|---|---|---|---|---|
| US016 | Iniciar Ideia no Discover Manualmente ou Importando Issues do GitHub | P1 | UC014 | [US016 - Iniciar Ideia no Discover Manualmente ou Importando Issues do GitHub.md](./US016%20-%20Iniciar%20Ideia%20no%20Discover%20Manualmente%20ou%20Importando%20Issues%20do%20GitHub.md) |
| US017 | Refinar Ideia em Conversa com Perguntas Estruturadas do Agente | P1 | UC015 | [US017 - Refinar Ideia em Conversa com Perguntas Estruturadas do Agente.md](./US017%20-%20Refinar%20Ideia%20em%20Conversa%20com%20Perguntas%20Estruturadas%20do%20Agente.md) |
| US018 | Recomeçar Conversa ou Recuperar Turno Interrompido | P2 | UC016 | [US018 - Recomecar Conversa ou Recuperar Turno Interrompido.md](./US018%20-%20Recomecar%20Conversa%20ou%20Recuperar%20Turno%20Interrompido.md) |
| US019 | Fechar Ideia, Revisar PRD e Confirmar Criação do Épico | P1 | UC017 | [US019 - Fechar Ideia, Revisar PRD e Confirmar Criacao do Epico.md](./US019%20-%20Fechar%20Ideia,%20Revisar%20PRD%20e%20Confirmar%20Criacao%20do%20Epico.md) |
| US020 | Descartar Ideia Inviável sem Poluir Backlog | P3 | UC018 | [US020 - Descartar Ideia Inviavel sem Poluir Backlog.md](./US020%20-%20Descartar%20Ideia%20Inviavel%20sem%20Poluir%20Backlog.md) |

### Ciclo de Vida de Épicos
| ID | User Story | Prioridade | Casos de Uso | Arquivo |
|---|---|---|---|---|
| US021 | Criar e Editar PRD de Épico Diretamente e Copiar Markdown | P1 | UC019 | [US021 - Criar e Editar PRD de Epico Diretamente e Copiar Markdown.md](./US021%20-%20Criar%20e%20Editar%20PRD%20de%20Epico%20Diretamente%20e%20Copiar%20Markdown.md) |
| US022 | Conduzir Refinamento Técnico e Aprovar Decisões por Rodadas | P1 | UC020 | [US022 - Conduzir Refinamento Tecnico e Aprovar Decisoes por Rodadas.md](./US022%20-%20Conduzir%20Refinamento%20Tecnico%20e%20Aprovar%20Decisoes%20por%20Rodadas.md) |
| US023 | Aprovar Épico e Preparar Feature Branch, ADRs, PR e Cards | P1 | UC021 | [US023 - Aprovar Epico e Preparar Feature Branch, ADRs, PR e Cards.md](./US023%20-%20Aprovar%20Epico%20e%20Preparar%20Feature%20Branch,%20ADRs,%20PR%20e%20Cards.md) |
| US024 | Acompanhar Execução do Épico, Tratar Mudanças e Concluir pelo Card Épico | P1 | UC022 | [US024 - Acompanhar Execucao do Epico, Tratar Mudancas e Concluir PR na Main.md](./US024%20-%20Acompanhar%20Execucao%20do%20Epico,%20Tratar%20Mudancas%20e%20Concluir%20PR%20na%20Main.md) |
| US025 | Arquivar Épico Permanentemente e Consultar Relatório Auditável | P1 | UC023 | [US025 - Arquivar Epico Permanentemente e Consultar Relatorio Auditavel.md](./US025%20-%20Arquivar%20Epico%20Permanentemente%20e%20Consultar%20Relatorio%20Auditavel.md) |
| US026 | Excluir Épico Definitivamente com Controle Administrativo | P2 | UC024 | [US026 - Excluir Epico Definitivamente com Controle Administrativo.md](./US026%20-%20Excluir%20Epico%20Definitivamente%20com%20Controle%20Administrativo.md) |

### Quadros Kanban, Cards, Cadeias e Handoffs
| ID | User Story | Prioridade | Casos de Uso | Arquivo |
|---|---|---|---|---|
| US027 | Gerenciar Múltiplos Quadros Kanban, Prefixos e Colunas | P1 | UC025 | [US027 - Gerenciar Multiplos Quadros Kanban, Prefixos e Colunas.md](./US027%20-%20Gerenciar%20Multiplos%20Quadros%20Kanban,%20Prefixos%20e%20Colunas.md) |
| US028 | Criar, Editar, Classificar Tipo e Excluir Cards no Kanban | P1 | UC026 | [US028 - Criar, Editar, Classificar Tipo e Excluir Cards no Kanban.md](./US028%20-%20Criar,%20Editar,%20Classificar%20Tipo%20e%20Excluir%20Cards%20no%20Kanban.md) |
| US029 | Movimentar Cards, Executar Ações em Lote e Arquivar Entrega Final | P1 | UC027 | [US029 - Movimentar Cards, Executar Acoes em Lote e Arquivar Entrega Final.md](./US029%20-%20Movimentar%20Cards,%20Executar%20Acoes%20em%20Lote%20e%20Arquivar%20Entrega%20Final.md) |
| US030 | Controlar Execução, Parada e Reinício de Cadeias de Agentes no Card | P1 | UC028 | [US030 - Controlar Execucao, Parada e Reinicio de Cadeias de Agentes no Card.md](./US030%20-%20Controlar%20Execucao,%20Parada%20e%20Reinicio%20de%20Cadeias%20de%20Agentes%20no%20Card.md) |
| US031 | Produzir, Recuperar e Editar Handoffs Estruturados Entre Colunas | P1 | UC029 | [US031 - Produzir, Recuperar e Editar Handoffs Estruturados Entre Colunas.md](./US031%20-%20Produzir,%20Recuperar%20e%20Editar%20Handoffs%20Estruturados%20Entre%20Colunas.md) |
| US032 | Acompanhar Logs em Tempo Real, Respostas e Fila de Vagas do Card | P1 | UC030 | [US032 - Acompanhar Logs em Tempo Real, Respostas e Fila de Vagas do Card.md](./US032%20-%20Acompanhar%20Logs%20em%20Tempo%20Real,%20Respostas%20e%20Fila%20de%20Vagas%20do%20Card.md) |
| US043 | Consultar Cards Finalizados do Projeto com Filtros e Paginação | P1 | UC041 | [US043 - Consultar Cards Finalizados do Projeto com Filtros e Paginacao.md](./US043%20-%20Consultar%20Cards%20Finalizados%20do%20Projeto%20com%20Filtros%20e%20Paginacao.md) |

### Local Runner, Clones Locais e Execução Isolada
| ID | User Story | Prioridade | Casos de Uso | Arquivo |
|---|---|---|---|---|
| US033 | Configurar, Parear e Monitorar Máquinas do Local Runner | P1 | UC031 | [US033 - Configurar, Parear e Monitorar Maquinas do Local Runner.md](./US033%20-%20Configurar,%20Parear%20e%20Monitorar%20Maquinas%20do%20Local%20Runner.md) |
| US034 | Solicitar, Confirmar e Acompanhar Clone Local no Runner | P1 | UC032 | [US034 - Solicitar, Confirmar e Acompanhar Clone Local no Runner.md](./US034%20-%20Solicitar,%20Confirmar%20e%20Acompanhar%20Clone%20Local%20no%20Runner.md) |
| US035 | Excluir Clone Local e Worktrees de Projeto com Segurança | P2 | UC033 | [US035 - Excluir Clone Local e Worktrees de Projeto com Seguranca.md](./US035%20-%20Excluir%20Clone%20Local%20e%20Worktrees%20de%20Projeto%20com%20Seguranca.md) |
| US036 | Executar Jobs em Worktrees Isoladas com Política de Comandos e Multi-Harness | P1 | UC034 | [US036 - Executar Jobs em Worktrees Isoladas com Politica de Comandos e Multi-Harness.md](./US036%20-%20Executar%20Jobs%20em%20Worktrees%20Isoladas%20com%20Politica%20de%20Comandos%20e%20Multi-Harness.md) |

### Observabilidade de Consumo, Triagem e Servidor MCP
| ID | User Story | Prioridade | Casos de Uso | Arquivo |
|---|---|---|---|---|
| US037 | Analisar Consumo de Tokens, Custos e Recuperação Estruturada | P1 | UC035 | [US037 - Analisar Consumo de Tokens, Custos e Recuperacao Estruturada.md](./US037%20-%20Analisar%20Consumo%20de%20Tokens,%20Custos%20e%20Recuperacao%20Estruturada.md) |
| US038 | Inspecionar Chamadas de Agente e Triar Oportunidades de Economia | P2 | UC036 | [US038 - Inspecionar Chamadas de Agente e Triar Oportunidades de Economia.md](./US038%20-%20Inspecionar%20Chamadas%20de%20Agente%20e%20Triar%20Oportunidades%20de%20Economia.md) |
| US039 | Operar Plataforma via Assistentes Externos com Servidor MCP | P1 | UC037 | [US039 - Operar Plataforma via Assistentes Externos com Servidor MCP.md](./US039%20-%20Operar%20Plataforma%20via%20Assistentes%20Externos%20com%20Servidor%20MCP.md) |
