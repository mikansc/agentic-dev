# US038 - Inspecionar Chamadas de Agente e Triar Oportunidades de Economia

## 1. Identificação e Enquadramento
- **ID:** US038
- **Épico / Domínio:** Observabilidade de Consumo, Triagem e Servidor MCP
- **Prioridade:** P2
- **Superfícies:** Interface Web (`/projects/:projectId/settings/usage` → `UsageCandidates` + `UsageCallList`, `/projects/:projectId/settings/usage/calls/:callId` → `UsageCallPage`), API REST (`GET /api/v1/projects/{project_id}/agent-calls`, `GET .../agent-calls/{call_id}`, `GET .../agent-call-groups`, `PUT .../agent-call-groups/triage`)
- **Casos de Uso Relacionados:** [UC036](../use-cases/UC036%20-%20Inspecionar%20Chamadas%20de%20Agente%20e%20Realizar%20Triagem%20de%20Economia.md)

## 2. História de Usuário
> **Como** membro ou líder técnico otimizando custos e desempenho de agentes,
> **Quero** inspecionar o detalhamento passo a passo de chamadas individuais (sem expor conteúdo sensível de prompts) e revisar grupos candidatos apontados por sinais automáticos de desperdício ou repetição para registrar decisões de triagem,
> **Para que** eu transforme etapas mecânicas em scripts, troque agentes superdimensionados por modelos menores ou reduza contexto inflado com rastreabilidade de versão.

## 3. Contexto e Motivação
- Totais agregados não revelam quais etapas executam trabalho repetitivo, inflam contexto ou falham em loop (`docs/adr/0be1387e-*`).
- Analisar sinais objetivos por grupo `(stage_kind, stage_key, agent)` e inspecionar os `UsageRecordStep` de cada chamada acelera otimizações baseadas em dados reais.

## 4. Critérios de Aceitação (Dado / Quando / Então)
### CA01 - Painel **Candidatos à economia** com 5 sinais automáticos
- **Dado** um grupo `(stage_kind, stage_key, agent)` com pelo menos 3 chamadas com dados de uso (`state != "none"`),
- **Quando** o painel `UsageCandidates` consulta `GET .../agent-call-groups`,
- **Então** o backend calcula e destaca até 5 sinais aplicáveis (**Mecânica**, **Repetida**, **Saída previsível**, **Contexto inflado**, **Desperdício**), assinaturas de ferramentas frequentes e alavanca sugerida, oferecendo atalho **Ver chamadas** para filtrar a lista.

### CA02 - Decisão de triagem por grupo e alerta de nova versão do agente
- **Dado** um grupo candidato com etapa definida (`stage_kind != null`),
- **Quando** o usuário seleciona uma decisão (`script` / **Virar script**, `smaller_model` / **Usar modelo menor**, `cache` / **Usar cache**, `keep` / **Manter como está**, ou `none` para limpar) com nota opcional em `UsageTriage` (`PUT .../triage`),
- **Então** a decisão atual é salva com autoria, data e versão do agente; caso o agente seja editado posteriormente (`group.agent_changed = true`), a interface sinaliza que o agente mudou recomendando revisão da triagem.

### CA03 - Inspeção passo a passo de chamada individual (`UsageCallPage`)
- **Dado** seleção de qualquer chamada na lista paginada/filtrável (`UsageCallList`),
- **Quando** abre `/settings/usage/calls/:callId` (`GET .../agent-calls/{call_id}`),
- **Então** visualiza resumo, duração, origem do custo, eventual indicador de truncamento (limite de 500 passos / 20 tools por passo) e lista ordenada de `UsageRecordStep` (`in`/`out`/`cache r`/`cache w`, `text_chars` e ferramenta/alvo resumido).

### CA04 - Origem, comandos legíveis e passos não informados
- **Dado** uma chamada do Claude gravada com origem e passos de terminal,
- **Quando** o usuário abre o detalhe da chamada,
- **Então** cada passo mostra o selo `agente principal`, `subagente` ou `origem não identificada`; os comandos aparecem sem o prefixo `cd` e, para leituras por `cat`/`sed`/`head`/`tail`, com o arquivo lido; a seção **Passos por origem** resume passos e tokens; e o passo sem nenhum contador do provedor mostra `não informado pelo provedor`.

### CA05 - Candidatos à economia por origem
- **Dado** grupos de chamadas com e sem divisão por origem,
- **Quando** o painel `UsageCandidates` é exibido,
- **Então** cada grupo traz os tokens por **Agente principal**, **Subagentes** e **Origem não identificada** (selo `parcial` quando há chamada cortada) e o aviso `Divisão por origem disponível desde <data>` quando o grupo tem chamadas sem a divisão.

### CA06 - Atalho para editar o agente sem conflito com as ações da linha
- **Dado** as listas **Chamadas**, **Detalhe da chamada** e **Candidatos à economia**,
- **Quando** o usuário clica no nome de um agente existente,
- **Então** abre `?agent=<uuid>` em Propriedades → Agentes, sem disparar a ação da linha (a data continua abrindo o detalhe da chamada e **Ver chamadas** continua filtrando a lista); agentes excluídos e chamadas internas da plataforma ficam como texto.

## 5. Regras e Restrições de Negócio
- **RN01:** `UsageRecordStep` registra apenas contagens numéricas e assinatura/alvo resumido de ferramentas (`MAX_TOOL_TARGET_CHARS = 200`), jamais armazenando prompts ou respostas inteiras.
- **RN02:** Chamadas sem dados de uso (`state = "none"`) ficam excluídas do numerador e denominador dos 5 sinais para evitar distorção.
- **RN04:** As ferramentas por passo e as skills por execução são o histórico que alimentou a virada das ações e skills dos agentes (migração `0063`, 90 dias); depois dela, a inspeção serve para revisar a seleção do agente (US015).
- **RN03:** Grupos sem etapa (`stage_kind == null`) exibem métricas e sinais, porém não aceitam gravação de triagem na UI.

- **RN04:** Tokens zerados do OpenRouter: conclusão provisória (caso B ou C) de que o provedor não informa tokens por mensagem; sem correção de parser, a marca `não informado pelo provedor` é a resposta (`docs/runbooks/openrouter-tokens-por-passo.md`).
- **RN05:** O resumo de comandos nunca guarda conteúdo bruto: só programa, subcomando e caminho relativo ao repositório.

## 6. Cenários de Borda e Segurança
- **CB01 - Filtro de data parcial (`from` sem `to`) ou nota acima de `TRIAGE_NOTE_MAX`:** Rejeitados com `422 validation_error`.
- **CB02 - Permissão de token:** Tokens `read` podem consultar chamadas e grupos; gravar decisão exige sessão web ou token `write`.

## 7. Definição de Pronto e Evidências de Referência
- **Critérios de Verificação:** Cálculo dos 5 sinais excluindo `state = "none"`, substituição idempotente de triagem com alerta `agent_changed`, paginação/ordenação de chamadas e detalhe `UsageRecordStep` sem vazar prompts.
- **Referências no Código:** `backend/app/api/v1/agent_calls.py`, `backend/app/api/v1/agent_call_groups.py`, `backend/app/services/candidates.py`, `backend/app/services/candidate_signals.py`, `backend/app/services/triage.py`, `frontend/src/pages/UsageCallPage.tsx`, `frontend/src/components/usage/UsageCandidates.tsx`, `frontend/src/components/usage/UsageTriage.tsx`, `frontend/src/components/usage/UsageCallDetail.tsx`, `frontend/src/components/usage/labels.ts`, `docs/runbooks/openrouter-tokens-por-passo.md`.
- **Specs e ADRs Associados:** `docs/adr/0be1387e-D1-esquema-da-migracao-0020.md`, `docs/adr/0be1387e-D1-estender-usage-records-e-criar-tabela-de.md`, `docs/adr/0be1387e-D3-contrato-do-runner-usage-steps-aditivo-n.md`, `docs/adr/0be1387e-D9-triagem-por-grupo-so-a-decisao-atual.md`, `docs/adr/f8e061c6-D1-resumo-de-comandos-pular-prefixos-e-most.md`, `docs/adr/f8e061c6-D5-exibicao-da-divisao-por-origem-na-api-e.md`, `docs/adr/f8e061c6-D6-passo-nao-informado-pelo-provedor-calcul.md`, `docs/adr/1cc2aba3-D9-virada-por-migracao-de-dados-com-acoes-e.md`.
