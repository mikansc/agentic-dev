# Product

<!-- impeccable:product-schema 1 -->

## Platform

web

## Users

- **Usuários primários:** Desenvolvedores solo e times de engenharia de software que auto-hospedam sua própria instância do plano de controle para coordenar desenvolvimento agêntico sobre repositórios GitHub da equipe ou pessoais.
- **Papéis na instância:**
  - **Administradores:** Gerenciam a lista fechada de usuários autorizados e auditoria de acessos (`/settings/users`), configurações globais da instância (`/settings/globals`), perfis de provedor cifrados e catálogo central de modelos/harnesses (`/settings/models`), além de exclusão definitiva de épicos.
  - **Membros:** Criam e operam projetos vinculados a um ou mais repositórios GitHub, gerenciam esses vínculos (rótulo, branch base, setup e ADRs por repositório, com desvínculo lógico seguro), conduzem conversas no Discover e no Refinamento Técnico, aprovam PRDs e decisões técnicas, gerenciam quadros Kanban, agentes e pipelines do projeto, acompanham consumo e operam suas próprias máquinas de Runner (`/runner`) e tokens pessoais (`/settings/tokens`).

## Product Purpose

O **Agentic Dev** é um plano de controle web self-hosted para orquestração de desenvolvimento de software agêntico vinculado ao GitHub. Ele existe para levar ideias brutas até código mergeado na `main` com governança explícita de produto e arquitetura — encadeando descoberta estruturada, especificação numerada, decisões técnicas revisáveis com ADRs e execução paralela de agentes locais em quadros Kanban reativos.

Sucesso significa transformar trabalho de engenharia em um fluxo rastreável, seguro e auditável de ponta a ponta (do PRD ao Pull Request), combinando automação por múltiplos harnesses CLI com aprovação humana nos marcos críticos, observabilidade em tempo real e visibilidade clara de tokens e custo estimado. Um projeto pode representar vários repositórios vinculados (por exemplo, API, frontend e biblioteca compartilhada), cada um com rótulo e configuração próprios, sem perder o histórico ao desvincular e reativar um repositório.

## Positioning

- **Cloud Control Plane + Local Runner via WebSocket reverso (`WSS`):** A interface web, o estado de projetos/épicos/Kanban e o servidor MCP rodam no plano de controle, enquanto todo acesso ao código-fonte, git worktrees isoladas, `gh` CLI, compilação, testes e execução de agentes CLI roda exclusivamente nas máquinas do desenvolvedor por conexão de saída — sem abrir portas locais, mapear IP público ou usar túneis.
- **Ciclo de Épicos orientado a especificação e ADRs:** Todo épico percorre um contrato formal (Discover em dois passos, com a ideia registrada primeiro — texto, arquivos Markdown e links de referência — e o refinamento iniciado depois, com confirmação do que o agente vai receber, seguido de perguntas estruturadas → PRD com `RF-NN`, `RNF-NN` e `US-NN` → Épico Técnico com decisões `D1`, `D2`… aprovadas individualmente ou enviadas para rodadas de revisão com detecção de alterações fora de escopo → criação automática de feature branch `epic/<id8>-<slug>`, gravação de ADRs no repositório ou publicação em comentário único no PR de feature conforme a opção `write_adrs` do projeto (congelada na primeira aprovação), PR em rascunho e geração de cards rastreáveis → merge dos PRs de cards na feature branch até o PR final para a `main`).
- **Execução multi-harness segura e resiliente:** Seleção centralizada de harnesses CLI (`claude`, `agy`, `codex`, extensível por registro declarativo no Catálogo de Modelos) com detecção automática de executáveis e roteamento entre máquinas do Runner, modelo de fallback opcional por agente (uma única tentativa com outro modelo de harness CLI — podendo ser de outro provedor — quando o principal falha por motivo elegível em **cards do Kanban**, **Discover**, **refinamento técnico** e **geração de cards**, não se aplicando a etapas sem inteligência artificial), proteção obrigatória de repositório (`WorkspaceGuard`) para agentes somente leitura, handoff estruturado versionado entre colunas do Kanban e recuperação multi-provedor de saídas estruturadas via `Instructor` + `LiteLLM`.

## Operating Context

- **Superfícies em uso conjunto:** Aplicação web desktop/navegador (`frontend/` em React 19 + Vite, rotas `/projects/:projectId/*`, `/runner` e `/settings/*`), daemon CLI local `agentic-runner` em máquinas macOS/Linux (`~/.agentic-runner/`) e clientes externos via Servidor MCP (`agentic-mcp`, remoto em `/mcp` ou local via `stdio` em ferramentas como Claude Code, Cursor e Claude Desktop).
- **Artefatos e rituais reais do fluxo:**
  - Repositórios GitHub conectados via GitHub App (um ou mais vínculos ativos por projeto, com importação de issues para o Discover) e clones locais de origem em `<raiz>/<repo>`; a criação seleciona vários repositórios no `RepoPicker` e a gestão de vínculos fica em **Propriedades → Geral → Repositórios**, com desvínculo lógico bloqueado enquanto houver cards não arquivados ou épicos em andamento e reativação pelo mesmo slug.
  - Conversas iterativas de refinamento (*grilling*) com bloqueio do chat livre enquanto houver perguntas estruturadas pendentes e retomada de sessão (`--resume`) entre turnos.
  - Múltiplos quadros Kanban por projeto com prefixos imutáveis (ex.: `SPEC-7`), colunas fixas de entrada/saída (`Backlog` e `Production`) e até 12 colunas configuráveis com cadeias de agentes, `auto_advance`, parada/reinício por passo da cadeia e produção/consumo de `<handoff>`; o handoff carrega referências (arquivos alterados e lidos, commits, PR, testes e lint) e chega a todos os agentes da coluna consumidora, inclusive em Play e reinício de passo.
  - Execução paralela isolada em git worktrees dedicadas por card, épico e conversa (`<data-dir>/worktrees/<projeto>/...`), com fila única por projeto (`Aguardando vaga`) e comando opcional de setup de worktree.
  - Veredito do agente em bloco `<agent_status>` (`success`/`error` com motivo) que interrompe a cadeia e o avanço automático em caso de erro, com precedência sobre o `<handoff>`; fluxo de revisão de PR encadeando os agentes **Mapeador → Corretor → Juiz** na coluna de Review.
  - Painel de consumo por projeto (`/projects/<id>/settings/usage`) com cartões, série temporal empilhada, quebra por agente/versão e por modelo, além de relatórios imutáveis (`report_snapshot`) imprimíveis em PDF para épicos arquivados.

## Capabilities and Constraints

- **Stack e restrições arquiteturais invioláveis (Constitution):**
  - **Frontend:** React 19, TypeScript em modo estrito, React Router, TanStack Query, `@dnd-kit`, Recharts e **Styled Components** com tema modular. **Tailwind CSS é estritamente proibido.**
  - **Backend:** Python 3.12+, FastAPI, SQLAlchemy 2.0 assíncrono, Alembic, PostgreSQL 16, Pydantic v2, `Instructor` + `LiteLLM` para normalização estruturada. Os vínculos de repositório vivem em `project_repositories` (com migração `0048` dos projetos existentes para um vínculo de mesmo UUID), mantendo as colunas antigas fora de `projects`.
  - **Local Runner & MCP:** CLI Python (`Typer`, `websockets`, `rich`) e servidor MCP Python com 87 operações equivalentes às regras de negócio da interface web, cobrindo leitura, quadros, Discover (o mesmo fluxo em dois passos da web: registrar, preparar o contexto e iniciar com `confirm=true`, um passo extra para assistentes), épicos (incluindo exposição de `write_adrs` congelado e do estado do comentário de ADRs; a republicação manual **Publicar de novo** é exclusiva da web/REST), Kanban, configuração (incluindo `write_adrs` nos projetos, criação e gestão de vínculos de repositório, catálogo de tags de agentes, modelo de fallback e esforço do fallback dos agentes), notas e templates de repositório.
- **Segurança, autenticação e permissões:**
  - Autenticação exclusiva via GitHub App com lista fechada cadastrada por administradores (sem cadastro público nem senha; primeiro administrador definido por `AGENTIC_ROOT_ADMIN_EMAIL`).
  - Tokens pessoais (`agd_pat_...`) segregados por escopo (`read`, `write`, `runner`) e credenciais de provedores cifradas com Fernet (somente escrita, nunca reexibidas).
  - Cada agente escolhe, por grupos, quais ações do Agentic Dev (operações do servidor MCP) pode chamar; agentes e ações novas começam desligados e um conjunto de operações irreversíveis, de configuração e de aprovação fica sempre bloqueado. As skills do cadastro valem como regra no Claude (as não listadas são desligadas). A plataforma preencheu a seleção dos agentes existentes com o uso dos últimos 90 dias e mostra o resumo da virada; jobs de card exigem runner com protocolo 20 e comentários de ADRs em projetos com `write_adrs = false` exigem protocolo 21 e o fallback em Discover/refinamento técnico exige protocolo 22 (o mínimo de registro continua 19).
  - O catálogo de tags de agentes é único na instância (compartilhado por todos os projetos) e gerido em **Propriedades → Agentes → Gerenciar tags** (e via MCP), com paleta fixa de 8 cores; renomear, recolorir ou excluir vale para todos os projetos, e a exclusão de tag em uso exige confirmação com os agentes e projetos afetados. As tags permitem organizar e filtrar a listagem de agentes sem alterar a execução nem a versão dos agentes.
  - Agentes são **somente leitura por padrão**: ferramentas de escrita e comandos com efeito externo são bloqueados e qualquer alteração residual na worktree é revertida ao fim do passo; escrita exige ativação explícita (`Pode gravar no repositório`).
  - O arquivamento de épicos é permanente (sem desarquivamento) e congela o snapshot de auditoria na mesma transação.
- **Modelo de implantação e escopo:** Operação self-hosted/interna (Docker Compose em desenvolvimento ou Render + Neon em produção). Não há escopo confirmado de SaaS comercial público, páginas de preços, cobrança ou multi-tenancy aberto.

## Brand Commitments

- **Nome do produto:** **Agentic Dev** (nome padrão da instância: `Agentic Dev Control Plane`, configurável por instância em `/settings/globals`).
- **Idioma:** Interface, copy de UX, estados vazios, mensagens de erro e documentação exclusivamente em **Português do Brasil (`pt-BR`)**, preservando termos técnicos consagrados do domínio (`Runner`, `Discover`, `Kanban`, `Backlog`, `Production`, `Handoff`, `PRD`, `ADR`, `Harness`, `Worktree`, `MCP`).
- **Voz e tom:** Técnico, direto, conciso e operacional — focado em estado real do sistema, diagnósticos acionáveis e previsibilidade para pessoas desenvolvedoras, sem linguagem promocional ou floreios.

## Evidence on Hand

- **Documentação e contratos reais:** `README.md`, `runner/README.md`, `mcp-server/README.md`, `deploy/README.md`, `docs/releases/` e `.specify/memory/constitution.md`.
- **Histórico de especificações e arquitetura:** 35 especificações de features e ADRs numeradas em `specs/001-core-platform/` a `specs/035-multi-cli-harnesses/`.
- **Implementação web existente:** SPA funcional em `frontend/src/` com 19 páginas cobrindo autenticação GitHub, quadros Kanban, Discover/revisão de PRD, Épicos (Produto, Técnico e Tarefas), Finalizados (cards arquivados do projeto em grade paginada, somente leitura, com filtros de busca, período, épico e usuário na URL), máquinas do Runner, Propriedades do projeto (Geral, Consumo, Agentes, Pipelines, Quadros) e Configurações da conta (Globais, Modelos, Tokens, Usuários/Auditoria).
- **Ausências explícitas (não fabricar):** Não há logotipo/marca gráfica dedicada, ativos fotográficos ou ilustrações proprietárias, depoimentos de clientes, estudos de caso externos, benchmarks públicos de mercado ou tabelas de preços. Trabalhos futuros não devem inventar provas sociais, clientes ou métricas comerciais.

## Product Principles

1. **Soberania local com coordenação central:** O plano de controle orquestra fluxos, histórico e visibilidade em tempo real, mas código-fonte, git worktrees e execução de ferramentas CLI permanecem estritamente nas máquinas do usuário via conexão reversa.
2. **Contratos explícitos antes de execução autônoma:** Agentes operam sobre especificações numeradas, decisões técnicas aprovadas individualmente, ADRs versionadas e handoffs validados — a automação acelera a entrega sem substituir pontos deliberados de revisão humana.
3. **Segurança por padrão e falha transparente:** Permissões começam restritas (agentes somente leitura, tokens com escopo mínimo, worktrees isoladas), saídas estruturadas contam com recuperação determinística sem inventar dados e indisponibilidades (como falta de Runner ou harness incompatível) falham cedo com mensagem clara e acionável.
4. **Operação técnica sem atrito de configuração:** Recursos complexos (múltiplos harnesses CLI, roteamento entre máquinas, múltiplos quadros e acompanhamento de custos) devem se apoiar em detecção automática, defaults retrocompatíveis e copy `pt-BR` objetiva.
