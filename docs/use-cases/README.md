# Casos de Uso do Agentic Dev

Catálogo completo dos casos de uso do **Agentic Dev**, derivado da análise do código-fonte (`backend/`, `frontend/`, `runner/`, `mcp-server/`), das especificações em [`specs/`](../../specs/) e das decisões arquiteturais em [`docs/adr/`](../adr/).

---

## Template Padrão de Caso de Uso

Todos os arquivos `UCXXX - <Nome>.md` deste diretório seguem exatamente a estrutura abaixo:

```markdown
# UCXXX - Nome do Caso de Uso

## 1. Visão Geral
- **ID:** UCXXX
- **Domínio:** <Nome do Domínio>
- **Objetivo:** <Objetivo principal e valor entregue>
- **Superfícies de Acesso:** <Interface Web, API REST, MCP, CLI, WebSocket>

## 2. Atores e Permissões
- **Ator Principal:** <Ator iniciador>
- **Atores Secundários:** <Atores ou sistemas participantes>
- **Pré-condições de Permissão:** <Papel, escopo de token ou permissão exigida>

## 3. Pré-condições
- <Estado prévio obrigatório para execução do fluxo>

## 4. Pós-condições
- **Em caso de sucesso:** <Estado final persistido, eventos WebSocket e efeitos colaterais>
- **Em caso de falha:** <Garantias de consistência/atomicidade>

## 5. Fluxo Principal
1. <Passo numerado ponta a ponta>

## 6. Fluxos Alternativos
- **FA01 - <Título>:** <Descrição do caminho alternativo>

## 7. Fluxos de Exceção e Erros
| Código / Status | Condição | Comportamento Esperado |
|---|---|---|
| `<HTTP / code / WS>` | `<Condição de falha>` | `<Resposta e comportamento do sistema>` |

## 8. Regras de Negócio
- **RN01:** <Regra verificada no código, ADR ou spec>

## 9. Contratos e Referências Técnicas
- **Endpoints / Tools / Comandos / Mensagens WS:** <Contratos exatos>
- **Modelos / Tabelas Principais:** <Entidades e campos-chave>
- **Arquivos de Referência no Código:** <Caminhos no repositório>
- **Specs e ADRs Relacionados:** <Referências>
```

---

## Índice de Casos de Uso

### Autenticação, Usuários e Auditoria
| ID | Caso de Uso | Arquivo |
|---|---|---|
| UC001 | Autenticar Usuário via GitHub OAuth | [UC001 - Autenticar Usuario via GitHub OAuth.md](./UC001%20-%20Autenticar%20Usuario%20via%20GitHub%20OAuth.md) |
| UC002 | Encerrar Sessão de Usuário | [UC002 - Encerrar Sessao de Usuario.md](./UC002%20-%20Encerrar%20Sessao%20de%20Usuario.md) |
| UC003 | Gerenciar Usuários e Papéis da Instância | [UC003 - Gerenciar Usuarios e Papeis da Instancia.md](./UC003%20-%20Gerenciar%20Usuarios%20e%20Papeis%20da%20Instancia.md) |
| UC004 | Consultar Trilha de Auditoria de Acessos | [UC004 - Consultar Trilha de Auditoria de Acessos.md](./UC004%20-%20Consultar%20Trilha%20de%20Auditoria%20de%20Acessos.md) |
| UC005 | Gerenciar Tokens de Acesso Pessoais | [UC005 - Gerenciar Tokens de Acesso Pessoais.md](./UC005%20-%20Gerenciar%20Tokens%20de%20Acesso%20Pessoais.md) |
| UC040 | Gerenciar Token Pessoal do GitHub do Usuário | [UC040 - Gerenciar Token Pessoal do GitHub do Usuario.md](./UC040%20-%20Gerenciar%20Token%20Pessoal%20do%20GitHub%20do%20Usuario.md) |

### Configurações da Instância, Provedores e Modelos
| ID | Caso de Uso | Arquivo |
|---|---|---|
| UC006 | Gerenciar Configurações Globais da Instância | [UC006 - Gerenciar Configuracoes Globais da Instancia.md](./UC006%20-%20Gerenciar%20Configuracoes%20Globais%20da%20Instancia.md) |
| UC007 | Gerenciar Perfis de Provedor de IA | [UC007 - Gerenciar Perfis de Provedor de IA.md](./UC007%20-%20Gerenciar%20Perfis%20de%20Provedor%20de%20IA.md) |
| UC008 | Gerenciar Catálogo Central de Modelos e Harnesses | [UC008 - Gerenciar Catalogo Central de Modelos e Harnesses.md](./UC008%20-%20Gerenciar%20Catalogo%20Central%20de%20Modelos%20e%20Harnesses.md) |
| UC009 | Testar Extração Estruturada de Modelo | [UC009 - Testar Extracao Estruturada de Modelo.md](./UC009%20-%20Testar%20Extracao%20Estruturada%20de%20Modelo.md) |

### Portfólio, Operações, Projetos e Agentes
| ID | Caso de Uso | Arquivo |
|---|---|---|
| UC010 | Monitorar Portfólio e Estado Operacional da Instância | [UC010 - Monitorar Portfolio e Estado Operacional da Instancia.md](./UC010%20-%20Monitorar%20Portfolio%20e%20Estado%20Operacional%20da%20Instancia.md) |
| UC011 | Criar Projeto Vinculado ao GitHub | [UC011 - Criar Projeto Vinculado ao GitHub.md](./UC011%20-%20Criar%20Projeto%20Vinculado%20ao%20GitHub.md) |
| UC012 | Configurar Propriedades Gerais e Pipelines de Estágio do Projeto | [UC012 - Configurar Propriedades Gerais e Pipelines de Estagio do Projeto.md](./UC012%20-%20Configurar%20Propriedades%20Gerais%20e%20Pipelines%20de%20Estagio%20do%20Projeto.md) |
| UC013 | Gerenciar Catálogo de Agentes do Projeto | [UC013 - Gerenciar Catalogo de Agentes do Projeto.md](./UC013%20-%20Gerenciar%20Catalogo%20de%20Agentes%20do%20Projeto.md) |
| UC038 | Gerenciar Catálogo de Templates de Repositório | [UC038 - Gerenciar Catalogo de Templates de Repositorio.md](./UC038%20-%20Gerenciar%20Catalogo%20de%20Templates%20de%20Repositorio.md) |
| UC039 | Criar Projeto e Repositório a partir de Template | [UC039 - Criar Projeto e Repositorio a partir de Template.md](./UC039%20-%20Criar%20Projeto%20e%20Repositorio%20a%20partir%20de%20Template.md) |

### Discover (Ideação e PRD)
| ID | Caso de Uso | Arquivo |
|---|---|---|
| UC014 | Criar Ideia no Discover e Importar Issues do GitHub | [UC014 - Criar Ideia no Discover e Importar Issues do GitHub.md](./UC014%20-%20Criar%20Ideia%20no%20Discover%20e%20Importar%20Issues%20do%20GitHub.md) |
| UC015 | Refinar Ideia em Conversa com Perguntas Estruturadas | [UC015 - Refinar Ideia em Conversa com Perguntas Estruturadas.md](./UC015%20-%20Refinar%20Ideia%20em%20Conversa%20com%20Perguntas%20Estruturadas.md) |
| UC016 | Recomeçar Conversa de Ideia ou Refinamento Técnico | [UC016 - Recomecar Conversa de Ideia ou Refinamento Tecnico.md](./UC016%20-%20Recomecar%20Conversa%20de%20Ideia%20ou%20Refinamento%20Tecnico.md) |
| UC017 | Fechar Ideia, Revisar PRD e Confirmar Criação do Épico | [UC017 - Fechar Ideia, Revisar PRD e Confirmar Criacao do Epico.md](./UC017%20-%20Fechar%20Ideia,%20Revisar%20PRD%20e%20Confirmar%20Criacao%20do%20Epico.md) |
| UC018 | Descartar Ideia em Refinamento | [UC018 - Descartar Ideia em Refinamento.md](./UC018%20-%20Descartar%20Ideia%20em%20Refinamento.md) |

### Ciclo de Vida de Épicos
| ID | Caso de Uso | Arquivo |
|---|---|---|
| UC019 | Criar e Editar PRD de Épico Diretamente | [UC019 - Criar e Editar PRD de Epico Diretamente.md](./UC019%20-%20Criar%20e%20Editar%20PRD%20de%20Epico%20Diretamente.md) |
| UC020 | Conduzir Refinamento Técnico e Rodadas de Revisão do Épico | [UC020 - Conduzir Refinamento Tecnico e Rodadas de Revisao do Epico.md](./UC020%20-%20Conduzir%20Refinamento%20Tecnico%20e%20Rodadas%20de%20Revisao%20do%20Epico.md) |
| UC021 | Aprovar Épico e Preparar Feature Branch, ADRs e Cards | [UC021 - Aprovar Epico e Preparar Feature Branch, ADRs e Cards.md](./UC021%20-%20Aprovar%20Epico%20e%20Preparar%20Feature%20Branch,%20ADRs%20e%20Cards.md) |
| UC022 | Acompanhar Progresso e Concluir Épico pelo Card Controlador | [UC022 - Acompanhar Progresso e Concluir PR de Feature do Epico.md](./UC022%20-%20Acompanhar%20Progresso%20e%20Concluir%20PR%20de%20Feature%20do%20Epico.md) |
| UC023 | Consultar Relatório e Arquivar Épico Permanentemente | [UC023 - Consultar Relatorio e Arquivar Epico Permanentemente.md](./UC023%20-%20Consultar%20Relatorio%20e%20Arquivar%20Epico%20Permanentemente.md) |
| UC024 | Excluir Épico Definitivamente | [UC024 - Excluir Epico Definitivamente.md](./UC024%20-%20Excluir%20Epico%20Definitivamente.md) |

### Quadros Kanban e Cards
| ID | Caso de Uso | Arquivo |
|---|---|---|
| UC025 | Gerenciar Múltiplos Quadros Kanban e Configurações de Colunas | [UC025 - Gerenciar Multiplos Quadros Kanban e Configuracoes de Colunas.md](./UC025%20-%20Gerenciar%20Multiplos%20Quadros%20Kanban%20e%20Configuracoes%20de%20Colunas.md) |
| UC026 | Criar, Editar, Classificar Tipo e Excluir Card no Kanban | [UC026 - Criar, Editar, Classificar Tipo e Excluir Card no Kanban.md](./UC026%20-%20Criar,%20Editar,%20Classificar%20Tipo%20e%20Excluir%20Card%20no%20Kanban.md) |
| UC027 | Mover Cards, Gerenciar Execução em Lote e Arquivar Card Final | [UC027 - Mover Cards, Gerenciar Execucao em Lote e Arquivar Card Final.md](./UC027%20-%20Mover%20Cards,%20Gerenciar%20Execucao%20em%20Lote%20e%20Arquivar%20Card%20Final.md) |
| UC028 | Controlar Execução de Card e Passos da Cadeia de Agentes | [UC028 - Controlar Execucao de Card e Passos da Cadeia de Agentes.md](./UC028%20-%20Controlar%20Execucao%20de%20Card%20e%20Passos%20da%20Cadeia%20de%20Agentes.md) |
| UC029 | Gerenciar Handoffs Estruturados Entre Colunas do Card | [UC029 - Gerenciar Handoffs Estruturados Entre Colunas do Card.md](./UC029%20-%20Gerenciar%20Handoffs%20Estruturados%20Entre%20Colunas%20do%20Card.md) |
| UC030 | Acompanhar Logs, Respostas e Fila de Vagas do Card | [UC030 - Acompanhar Logs, Respostas e Fila de Vagas do Card.md](./UC030%20-%20Acompanhar%20Logs,%20Respostas%20e%20Fila%20de%20Vagas%20do%20Card.md) |
| UC041 | Consultar Cards Finalizados com Filtros e Paginação | [UC041 - Consultar Cards Finalizados com Filtros e Paginacao.md](./UC041%20-%20Consultar%20Cards%20Finalizados%20com%20Filtros%20e%20Paginacao.md) |

### Local Runner, Clones e Execução Isolada
| ID | Caso de Uso | Arquivo |
|---|---|---|
| UC031 | Configurar, Operar e Monitorar Daemon do Local Runner | [UC031 - Configurar, Operar e Monitorar Daemon do Local Runner.md](./UC031%20-%20Configurar,%20Operar%20e%20Monitorar%20Daemon%20do%20Local%20Runner.md) |
| UC032 | Gerenciar Clones Locais e Solicitar Confirmação de Clone | [UC032 - Gerenciar Clones Locais e Solicitar Confirmacao de Clone.md](./UC032%20-%20Gerenciar%20Clones%20Locais%20e%20Solicitar%20Confirmacao%20de%20Clone.md) |
| UC033 | Excluir Clone Local e Worktrees de Projeto com Segurança | [UC033 - Excluir Clone Local e Worktrees de Projeto com Seguranca.md](./UC033%20-%20Excluir%20Clone%20Local%20e%20Worktrees%20de%20Projeto%20com%20Seguranca.md) |
| UC034 | Executar Jobs em Worktrees Isoladas com Política de Comandos e Multi-Harness | [UC034 - Executar Jobs em Worktrees Isoladas com Politica de Comandos e Multi-Harness.md](./UC034%20-%20Executar%20Jobs%20em%20Worktrees%20Isoladas%20com%20Politica%20de%20Comandos%20e%20Multi-Harness.md) |

### Consumo de Tokens, Chamadas e Triagem
| ID | Caso de Uso | Arquivo |
|---|---|---|
| UC035 | Analisar Consumo de Tokens e Custos Estimados do Projeto e Épico | [UC035 - Analisar Consumo de Tokens e Custos Estimados do Projeto e Epico.md](./UC035%20-%20Analisar%20Consumo%20de%20Tokens%20e%20Custos%20Estimados%20do%20Projeto%20e%20Epico.md) |
| UC036 | Inspecionar Chamadas de Agente e Realizar Triagem de Economia | [UC036 - Inspecionar Chamadas de Agente e Realizar Triagem de Economia.md](./UC036%20-%20Inspecionar%20Chamadas%20de%20Agente%20e%20Realizar%20Triagem%20de%20Economia.md) |

### Servidor MCP
| ID | Caso de Uso | Arquivo |
|---|---|---|
| UC037 | Integrar Assistentes Externos via Servidor MCP Local ou Remoto | [UC037 - Integrar Assistentes Externos via Servidor MCP Local ou Remoto.md](./UC037%20-%20Integrar%20Assistentes%20Externos%20via%20Servidor%20MCP%20Local%20ou%20Remoto.md) |
