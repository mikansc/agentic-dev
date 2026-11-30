# Nota de release: Saídas estruturadas multi-provedor (Instructor)

A plataforma passa a recuperar saídas estruturadas em duas camadas — retomada somente leitura no `agentic-runner` para
Handoff e normalização multi-provedor via `Instructor` + `LiteLLM` no `backend` — além de suportar 7 provedores em
**Perfis de Provedor**, modelos exclusivos da plataforma (`litellm`) em **Modelos** (`/settings/models`), modelo padrão
e diagnóstico em **Configurações** (`/settings/globals`) e rastreamento dedicado em **Consumo**. Esta nota é para quem
implanta a entrega.

## O que muda

- **Recuperação de saídas estruturadas em duas camadas, sem inventar conteúdo:**
  - **Camada 1 (`agentic-runner`) — retomada `--resume` somente leitura no Handoff:** quando o último agente de uma
    coluna produtora de handoff falha na validação de `<handoff>{...}</handoff>` e possui sessão retomável (sem
    `command` próprio e com `{session_flags}` no template), o runner faz até 1 tentativa com `--resume` sob
    `WorkspaceGuard` e flags somente leitura informando o erro exato. Se corrigir, preserva o texto completo da 1ª
    resposta, soma o consumo das duas chamadas e registra o aviso `handoff_retried`. Se continuar inválido (ou sem
    sessão retomável), o runner **preserva `commit_hash` e `pr_url`** já produzidos e envia a resposta bruta
    (`handoff_unparsed`) ao `backend` antes de qualquer falha do card.
  - **Camada 2 (`backend`) — normalização com `Instructor` + `LiteLLM`:** quando a leitura estrutural direta falha em
    **Handoff**, **fechamento de PRD no Discover**, **fechamento de decisões no Refinamento Técnico**, **Geração de
    Cards** ou em **blocos estruturados de perguntas no chat do Discover**, o `backend` tenta extrair o contrato
    esperado (`temperature=0`, até 2 retentativas guiadas pelos erros de validação e timeout de 30s), registrando
    `handoff_normalized` ou `envelope_normalized`. Respostas vazias, recusas ou textos sem substância mínima retornam
    como irrecuperáveis sem fabricar requisitos, decisões, cards ou resumos (em handoffs com resumo válido, listas não
    mencionadas de `decisions`, `pending` e `risks` saem vazias).
- **7 provedores em Perfis de Provedor (`/settings/models`).** Lista fechada: `Anthropic` (padrão em novos cadastros e
  preservado em todos os perfis existentes), `OpenAI`, `Gemini`, `DeepSeek` e `OpenRouter` (com **URL base opcional**,
  usando o endereço oficial padrão quando em branco) e `Ollama` e `OpenAI Compatível (Custom)` (com **URL base
  obrigatória**). Enquanto houver modelos `claude` vinculados a um perfil `Anthropic`, trocar o provedor para outro é
  bloqueado (`409`).
- **`harness = "litellm"` e `instructor_mode` em Modelos (`/settings/models`).** O tipo de execução (`harness`) é
  definido na criação e fica somente leitura na edição: `claude` (agentes CLI no runner + plataforma, restrito a perfis
  `Anthropic` ou login local do CLI) ou `litellm` (exclusivo para chamadas da plataforma, exige Perfil de Provedor e
  não pode ser associado a Agentes de projeto). Cada modelo configura seu `instructor_mode`: `auto` (padrão por
  provedor), `tools`, `json` ou `md_json`.
- **Modelo padrão opcional e diagnóstico em Configurações (`/settings/globals` e `/settings/models`).** Administradores
  (`settings.manage`) podem definir um **Modelo padrão de normalização** em `/settings/globals` (tratado como "em uso"
  na exclusão do catálogo, no bloqueio de remoção do perfil e limpo em **Restaurar padrões**). Sem modelo padrão
  definido, o `backend` usa automaticamente o modelo e o perfil do próprio agente quando disponível. A ação **Testar
  extração estruturada** valida qualquer modelo com perfil tanto na tabela de `/settings/models` quanto ao lado do
  seletor em `/settings/globals` (antes ou depois de salvar), exibindo status, modo efetivo, tokens e latência sem
  gravar consumo em projetos.
- **Consumo dedicado de `Plataforma` (`backend`).** Cada chamada de normalização executada em fluxos de projeto grava um
  registro próprio em [Consumo do Claude](../../README.md#consumo-do-claude) com origem **Plataforma**
  (`source = "backend"`, estágio `structured_fallback`), somando tokens e custo ao projeto e ao épico correspondente.

## O que não muda

- **Perfis de Provedor e modelos já cadastrados seguem funcionando sem ação manual.** Todos os perfis anteriores
  permanecem como `Anthropic`, e os modelos existentes recebem `harness = "claude"` e `instructor_mode = "auto"`.
- **Agentes sem Perfil de Provedor (login local do CLI)** continuam rodando normalmente no runner; se também não houver
  modelo padrão global configurado, a normalização no `backend` apenas fica inativa sem erro adicional.
- **Turnos em texto livre no chat do Discover** não disparam nenhuma chamada extra: a normalização no chat só entra
  quando a resposta contém tentativa identificável de bloco estruturado que falhou na validação direta.
- **Violações de regra de negócio não acionam normalização.** Se a estrutura já for válida (de primeira ou após
  normalizar) e uma regra de domínio rejeitar o conteúdo (como omitir o resumo na 1ª rodada técnica ou alterar decisões
  fora do escopo), o fluxo falha diretamente com o erro de negócio.
- **Agentes com `command` próprio e templates de `--agent-command` sem `{session_flags}`** executam sem retomada
  `--resume` no runner (para habilitar a retomada num template customizado, inclua `{session_flags}`).

## Como implantar

1. **Implante o backend.** A migração `0030` (`0030_structured_output_recovery`) roda sozinha no deploy; em ambiente
   local, rode `cd backend && uv sync && uv run alembic upgrade head`. O protocolo WebSocket permanece na versão
   **`v9`**, então **nenhum runner ativo é desconectado com `4426`** durante a implantação gradual. Assim que o
   `backend` sobe, a normalização via `Instructor`/`LiteLLM` já passa a funcionar imediatamente para Discover (PRD e
   chat), Refinamento Técnico e Geração de Cards (usando o modelo padrão global ou o perfil do agente).
2. **(Opcional) Configure e valide o modelo de normalização.** Em `/settings/models`, cadastre ou revise um Perfil de
   Provedor e um modelo (`claude` com perfil ou `litellm`), selecione-o como modelo padrão em `/settings/globals` se
   quiser centralizar o fallback num modelo rápido e econômico, e acione **Testar extração estruturada** para confirmar
   credenciais, modo efetivo e latência.
3. **Atualize o `agentic-runner` em cada máquina e reinicie-o** (`cd runner && uv sync` seguido de
   `agentic-runner stop && agentic-runner start`). Runners antigos (`v9`) continuam conectados e operando com a
   validação estrita anterior de handoff; à medida que cada máquina atualiza o `agentic-runner`, entram em vigor a
   retomada `--resume` somente leitura no Handoff, a preservação de `commit_hash` e `pr_url` mesmo quando o handoff
   falha e a delegação ao fallback de Handoff no `backend`.
