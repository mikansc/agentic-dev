# US011 - Monitorar Frota e Acelerar Navegação via Shell e Paleta de Comandos

## 1. Identificação e Enquadramento
- **ID:** US011
- **Épico / Domínio:** Portfólio, Projetos, Pipelines e Agentes
- **Prioridade:** P1
- **Superfícies:** Interface Web (`/` `HomePage`, `AppShell`, `OperationsStrip`, `CommandPalette`, `OpsLiveRegion`, entrada **Templates**)
- **Casos de Uso Relacionados:** [UC010](../use-cases/UC010%20-%20Monitorar%20Portfolio%20e%20Estado%20Operacional%20da%20Instancia.md), [UC038](../use-cases/UC038%20-%20Gerenciar%20Catalogo%20de%20Templates%20de%20Repositorio.md), [UC039](../use-cases/UC039%20-%20Criar%20Projeto%20e%20Repositorio%20a%20partir%20de%20Template.md)

## 2. História de Usuário
> **Como** pessoa desenvolvedora recorrente na plataforma,
> **Quero** ter uma página inicial enxuta com o estado ao vivo dos projetos e uma barra de status + paleta de comandos global por teclado (`Cmd/Ctrl-K`),
> **Para que** eu identifique instantaneamente jobs rodando, em fila ou falhos e salte para qualquer projeto ou execute ações sem depender do mouse.

## 3. Contexto e Motivação
- O shell anterior teletransportava o usuário diretamente para o último projeto, duplicava telemetria na Home e não diferenciava estado ocioso saudável de falha (`specs/037-home-shell-redesign`, `specs/038-home-shell-refine`).
- Usuários avançados precisam tanto de navegação contextual (breadcrumbs de projeto e seção, `/runner` e `/settings` no nível da instância) quanto de aceleração acessível via teclado.

## 4. Critérios de Aceitação (Dado / Quando / Então)
### CA01 - Página inicial enxuta como launcher da frota
- **Dado** um usuário autenticado acessando `/`,
- **Quando** a página carrega,
- **Então** ela lista os projetos (priorizando recentes com selo neutro `Recente` e `ProjectStatusChip` mostrando running/queued/failed), exibe até 8 atividades recentes não `idle` (`RecentActivity`) e oferece exatamente uma ação primária (**Novo projeto** ou **Criar o primeiro projeto** quando vazia), sem repetir os totais da faixa operacional.

### CA02 - Faixa operacional única em tempo real no shell
- **Dado** qualquer rota autenticada carregada em `AppShell`,
- **Quando** há jobs em execução, fila ou falha (ou quando tudo está zerado),
- **Então** `OperationsStrip` exibe uma única vez o resumo (`running`, `queued`, `failed` ou badge neutro `"Sem atividade"`), tokens do dia no fuso do cliente e rótulo textual do canal em tempo real (`Ao vivo` / `Reconectando…`), distinto do estado das máquinas de Runner.

### CA03 - Paleta de comandos com navegação e ações contextuais
- **Dado** o usuário em qualquer página pressionando `Cmd/Ctrl-K`,
- **Quando** digita termos (com normalização sem acentos) e navega com setas/`Tab`,
- **Então** o foco permanece preso dentro de `CommandPalette`, cada opção ativa é anunciada via `aria-activedescendant`, e `Enter` salta para projetos, `/templates`, `/runner`, `/settings` ou executa ações registradas no contexto (ex.: `Novo projeto`, `Novo card`, `Executar seleção`, `Cancelar seleção`, `Mover seleção…`).

## 5. Regras e Restrições de Negócio
- **RN01:** Cards em estado `idle` não poluem a lista de atividade recente (`_recent`).
- **RN02:** Mudanças reais na faixa operacional são coalescidas em uma única região acessível (`OpsLiveRegion`), nunca re-anunciando valores idênticos entre ciclos.
- **RN03:** Itens de navegação recolhidos e alvos em telas pequenas expõem rótulos acessíveis (`pt-BR`) e área mínima clicável para uso móvel (com ação primária acessível na zona do polegar).
- **RN04:** A entrada **Templates** aparece na faixa operacional do shell e na paleta de comandos (`nav-templates`, hint "Criar projeto por template") em qualquer rota de nível de instância, levando a `/templates` sem depender de um projeto aberto.

## 6. Cenários de Borda e Segurança
- **CB01 - Queda de WebSocket ou erro de rede:** `OperationsStrip` muda para `Reconectando…` (nunca só por cor) e `HomePage` exibe erro recuperável com botão **Tentar novamente**.
- **CB02 - Instância recém-instalada sem projetos:** Exibe estado de ativação com breve explicação do fluxo e ação única para criar o primeiro projeto.
- **CB03 - Rascunhos em formulários extensos:** Formulários de projeto e card preservam rascunhos em andamento ao navegar, inclusive ao abrir `/templates` pelo atalho do `ProjectForm`.

## 7. Definição de Pronto e Evidências de Referência
- **Critérios de Verificação:** Home launcher sem telemetria duplicada, faixa operacional com WebSocket ao vivo, paleta `Cmd/Ctrl-K` com focus trap e comandos contextuais, entrada **Templates** disponível no shell e na paleta, acessibilidade WAI-ARIA.
- **Referências no Código:** `backend/app/api/v1/operations.py`, `backend/app/services/operations.py`, `frontend/src/pages/HomePage.tsx`, `frontend/src/pages/TemplatesPage.tsx`, `frontend/src/components/operations/OperationsStrip.tsx`, `frontend/src/components/layout/CommandPalette.tsx`, `frontend/src/components/layout/AppShell.tsx`, `frontend/src/routes/paths.ts`.
- **Specs e ADRs Associados:** `specs/037-home-shell-redesign/spec.md`, `specs/038-home-shell-refine/spec.md`, `specs/005-frontend-navigation-refactor/adr-0004-frontend-routing.md`.
