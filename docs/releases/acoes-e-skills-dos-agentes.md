# Nota de release: Ações e skills dos agentes, virada e texto do agente em duas partes

Cada agente passa a escolher quais ações do Agentic Dev (operações do servidor MCP) pode chamar, e a lista de skills do
cadastro vira regra no Claude. Os agentes existentes foram preenchidos com o uso real dos últimos 90 dias, e o texto do
agente de card ganha uma parte fixa que o Claude pode reaproveitar entre execuções. **Atualizar o `agentic-runner` é
obrigatório para executar cards** (protocolo 20). Esta nota é para quem implanta a entrega.

## O que muda

- **Ações por grupos no cadastro (`/projects/:id/settings/agents`).** **Ações do agente** lista as operações do MCP em 7
  grupos (Consulta, Cards, Movimentação, Execução, Épicos, Discover e Notas). O que fica gravado é a lista de nomes de
  operação (`actions`), não o grupo: o grupo aparece parcial quando só parte dele está marcada, e uma ação criada depois
  nunca entra sozinha (aparece como **Nova · desligada**). Agentes novos nascem sem ações.
- **Bloqueios fixos.** As operações irreversíveis, de configuração e de aprovação ou fechamento que depende de pessoa
  aparecem em **Sempre bloqueadas**, com o motivo, e nenhum agente as executa. O runner as nega em todo job de card, em
  qualquer harness, mesmo que o backend não mande a lista.
- **Catálogo único com 80 operações.** `contracts/agent-actions.json` classifica cada operação; o servidor MCP passa a
  ter 80 operações com `list_agent_actions`, e `create_agent` e `update_agent` aceitam `actions`. A API serve o catálogo
  em `GET /api/v1/agent-actions` e recusa com `422` nome desconhecido ou bloqueado.
- **Skills como regra no Claude.** O runner desliga as skills do repositório e do usuário que não estão na lista do
  agente (lista vazia desliga todas). Skill listada que não existe gera o aviso `skill_not_found` sem falhar o passo, e o
  detalhe do agente mostra as que a última execução da versão não achou. Skills de plugins de marketplace ficam fora do
  controle.
- **Avisos no cadastro e na execução.** O cadastro avisa quando o agente usa modelo (principal ou fallback) fora do
  Claude (só os bloqueios fixos valem) ou comando personalizado (a plataforma não controla ações, skills nem
  bloqueios). Na execução, `tool_flags_missing` avisa que o `AGENTIC_AGENT_COMMAND` do runner não tem `{tool_flags}` e
  que nem a seleção nem a regra de skills foram aplicadas.
- **Virada (migração `0063`).** No deploy, cada agente usado em colunas recebe as ações e as skills que chamou nos
  últimos 90 dias (só passos com detalhe de uso), sem as bloqueadas, com a versão incrementada e um resumo
  (`rollout_summary`) exibido enquanto a versão for a da virada. Agentes sem histórico ficam sem ações e sem skills,
  marcados. Agentes fora de pipelines de coluna não mudam.
- **Ordem do texto do agente de card.** A parte fixa (prompt do agente, regras de workspace, handoff e veredito) vai como
  system prompt no Claude pelo novo placeholder `{system_prompt_flags}`
  (`--append-system-prompt-file` e `--exclude-dynamic-system-prompt-sections`); `{prompt}` leva só a parte variável.
  Template sem o placeholder, comando próprio e `agy` recebem as duas partes concatenadas, a fixa primeiro.
- **Protocolo 19.** O `StepSpec` dos jobs de card leva `restricted`, `actions` e `denied_actions`. Jobs de card só são
  despachados para runners no protocolo 20 ou superior.

## O que não muda

- **O mínimo de registro do runner continua 19** (`MIN_RUNNER_PROTOCOL_VERSION`, elevado pelo épico 3d19367b): esta
  entrega não desconecta nenhum runner com `4426`. Discover e jobs de épico continuam aceitando o protocolo 19.
- **Agentes com comando próprio** não recebem flags: nada é aplicado a eles, e o cadastro avisa disso.
- **Handoff e veredito** mantêm texto e extração.
- **Nenhuma mudança de permissão de escrita:** `can_write` e a proteção da worktree funcionam como antes.

## Como implantar

1. **Implante o backend.** A migração `0063` (`0063_agent_actions_rollout`) roda sozinha no deploy; em ambiente local,
   rode `cd backend && uv sync && uv run alembic upgrade head`. O arquivo `contracts/agent-actions.json` precisa estar na
   imagem do backend. O downgrade restaura as skills e ações anteriores dos agentes que carregam o resumo; a versão não
   volta.
2. **Atualize o `agentic-runner` em cada máquina antes de rodar cards (obrigatório).** Pacote `agentic-runner` 0.14.0,
   protocolo 20: `cd runner && uv sync` seguido de `agentic-runner stop && agentic-runner start`. Enquanto o runner
   estiver abaixo do protocolo 20, o card fica em `queued` com "Runner desatualizado: para executar cards, o servidor
   exige o protocolo 20. Atualize o agentic-runner; o card segue na fila e roda quando houver um runner atualizado." e
   roda sozinho quando um runner atualizado conectar.
3. **Confira o `AGENTIC_AGENT_COMMAND`.** Se você o definiu, mantenha `{tool_flags}` (ações e skills) e inclua
   `{system_prompt_flags}` para ganhar a separação do texto; sem o segundo, nada quebra.
4. **Revise os agentes.** Abra os agentes de colunas, leia o resumo da virada e marque de novo as ações usadas raramente
   (fora da janela de 90 dias) e as skills que o histórico não registrou.
5. **Confirme o nome do servidor MCP.** A seleção depende de o servidor estar registrado no Claude Code como
   `agentic-dev`, como o README já exige.

## Limites conhecidos

- A garantia é do cliente (runner): num agente com escrita, trate a seleção como defesa em profundidade.
- Usos raros fora da janela de 90 dias, ou de passos sem detalhe de uso, exigem ajuste manual.
- No `agy` valem só os bloqueios fixos; fora do Claude a seleção de ações e de skills não é aplicada.

## Atualização subsequente (protocolo 22)

- O épico `3d2a411e` elevou o protocolo do runner para **protocolo 22** (pacote `agentic-runner` 0.17.0) para suportar fallback automático também em Discover e refinamento técnico (`DISCOVER_DISPATCH` / `DISCOVER_FINISHED`). O mínimo de registro permanece **19**, jobs de card seguem exigindo no mínimo o protocolo **20** e comentários únicos de ADRs seguem exigindo o protocolo **21**; o aviso `HARNESS_NOTICE` permanece exclusivo do cadastro/listagem de agentes.
