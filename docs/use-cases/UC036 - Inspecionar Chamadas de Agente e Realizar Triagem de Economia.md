# UC036 - Inspecionar Chamadas de Agente e Realizar Triagem de Economia

## 1. Visão Geral
- **ID:** UC036
- **Domínio:** Consumo de Tokens, Chamadas e Triagem
- **Objetivo:** Inspecionar o registro detalhado de chamadas individuais de agentes (incluindo passos internos, tokens por passo, ferramentas utilizadas e origem do custo) e avaliar grupos de chamadas semelhantes por etapa/agente através de 5 sinais automáticos de economia para registrar decisões de triagem.
- **Superfícies de Acesso:** Interface Web (`/projects/:projectId/settings/usage` → `UsageCandidates`, `UsageCallList`, `/projects/:projectId/settings/usage/calls/:callId` → `UsageCallPage`), API REST (`GET /api/v1/projects/{project_id}/agent-calls`, `GET /api/v1/projects/{project_id}/agent-calls/{call_id}`, `GET /api/v1/projects/{project_id}/agent-call-groups`, `PUT /api/v1/projects/{project_id}/agent-call-groups/triage`).

## 2. Atores e Permissões
- **Ator Principal:** Usuário autenticado (membro ou administrador).
- **Atores Secundários:** Sistema de cálculo de sinais (`candidate_signals.py`, `candidates.py`).
- **Pré-condições de Permissão:** Qualquer usuário autenticado pode listar/inspecionar chamadas e gravar decisões de triagem de grupos do projeto (requer escopo `write` em PAT para `PUT .../triage`).

## 3. Pré-condições
- Projeto existe e possui registros de chamadas em `usage_records` (com passos opcionais em `usage_record_steps`).

## 4. Pós-condições
- **Em caso de sucesso:**
  - Listagem e detalhe de chamadas exibem metadados da chamada, passo a passo (`Passo 1..N` com modelo, quebra de tokens `in`/`out`/`cache r`/`cache w`, `text_chars` e ferramentas acionadas sem expor prompts/conteúdo bruto), o selo de origem de cada passo (`agente principal`, `subagente` ou `origem não identificada`) e a seção **Passos por origem** com a contagem de passos e os tokens por origem.
  - Passo cujo provedor não enviou nenhum contador (os quatro tipos valem zero) mostra `não informado pelo provedor` no lugar dos tokens, e a seção de origem soma `N passos sem tokens informados pelo provedor`.
  - Painel **Candidatos à economia** exibe grupos `(stage_kind, stage_key, agent)` com métricas agregadas, tokens por origem (**Agente principal**, **Subagentes**, **Origem não identificada**, selo `parcial`), assinaturas de ferramentas mais comuns e até 5 sinais de economia ativos com alavanca sugerida.
  - Decisão de triagem (`script`, `smaller_model`, `cache`, `keep` ou `none` para limpar) salva substituindo a decisão atual do grupo (`decided_by`, `decided_at`, `agent_version`, `note`).
- **Em caso de falha:**
  - Falha na validação impede gravação de triagem inválida (`422`).

## 5. Fluxo Principal
1. Na aba **Propriedades → Consumo** (`/projects/:id/settings/usage`), além dos gráficos, o frontend consulta `GET /api/v1/projects/{project_id}/agent-call-groups` e `GET /api/v1/projects/{project_id}/agent-calls`.
2. Em **Candidatos à economia** (`UsageCandidates`), o backend agrega chamadas em SQL por `(stage_kind, stage_key, agent)` e avalia os **5 sinais automáticos** (ativados quando o grupo tem `>= 3` chamadas com uso):
   - **Mecânica (`mechanical`):** `>= 5` passos e `>= 50%` de passos puramente mecânicos.
   - **Repetida (`repeated`):** `>= 60%` das chamadas compartilham a mesma `tool_signature`.
   - **Saída previsível (`predictable_output`):** `>= 60%` de chamadas JSON curtas (`output_tokens <= 5%` dos tokens de entrada).
   - **Contexto inflado (`inflated_context`):** `>= 20.000` tokens de entrada por passo com leitura de cache `<= 50%`.
   - **Desperdício (`waste`):** `>= 20%` dos tokens consumidos por chamadas `failed`, `cancelled` ou retries.
3. Para cada grupo candidato com etapa definida, o usuário pode clicar em **Ver chamadas** (filtrando a lista abaixo) ou registrar uma decisão de triagem em `UsageTriage` (`Virar script`, `Usar modelo menor`, `Usar cache`, `Manter como está` ou `Sem decisão` + nota opcional).
4. O frontend envia `PUT /api/v1/projects/{project_id}/agent-call-groups/triage`; o backend substitui (ou remove, se `none`) a decisão atual daquele grupo gravando autoria, data e versão do agente no momento da decisão.
5. Ao clicar em uma chamada na lista `UsageCallList` (paginada, ordenável por `cost`, `occurred_at` etc., filtrável por agente, etapa, status e estado de uso), navega para `/settings/usage/calls/:callId` (`UsageCallPage`).
6. `UsageCallDetail` consulta `GET /api/v1/projects/{project_id}/agent-calls/{call_id}` e exibe resumo da chamada, duração, origem de custo, truncamento (se ultrapassou limites de 500 passos / 20 tools por passo) e lista completa de `UsageRecordStep`.

## 6. Fluxos Alternativos
- **FA01 - Alerta de versão alterada após triagem:**
  1. Se o agente foi editado e teve sua `version` incrementada após a última decisão de triagem (`group.agent_changed = true`), `UsageTriage` exibe aviso destacando a versão em que a triagem foi feita e recomendando revisão.
- **FA02 - Chamada sem etapa associada:**
  1. Grupos sem etapa (`stage_kind == null`) exibem métricas e sinais normalmente, mas ficam bloqueados para triagem na UI (`"Chamadas sem etapa não podem ser triadas."`).

- **FA03 - Resumo de comandos do terminal:**
  1. O alvo gravado para um comando de terminal pula os prefixos `cd`, `export` e `pushd` (se só houver prefixo, o resumo é o próprio prefixo), em vez de mostrar `cd`.
  2. Para `cat`, `sed`, `head`, `tail`, `nl` e `rtk read`, o alvo é `programa caminhos`, com o caminho relativo ao repositório; fora dele aparece `(fora do repo)`. Opções, expressão do `sed` e destino de redirecionamento nunca entram; operando dinâmico reduz o alvo ao programa. O excedente de 200 caracteres vira ` (+N)`.
  3. No Claude, a pasta corrente é acompanhada entre comandos só no agente principal (e só quando o comando termina sem erro, com destino estático dentro do repositório); subagentes partem da raiz. Chamadas antigas mantêm o resumo antigo.
- **FA04 - Passos e chamadas sem origem:**
  1. Passo sem origem informada aparece como `origem não identificada` (nunca presumido agente principal) e a chamada inteira entra no balde não identificado, com a nota de que os tokens somam só os passos coletados e podem não fechar com o total.
  2. Chamada cortada no limite de passos exibe a nota `Divisão parcial` (`partial = true`).
- **FA05 - Tokens zerados do OpenRouter (investigação D7):**
  1. Não há harness OpenRouter: as execuções usam o harness `claude` com `ANTHROPIC_BASE_URL`. O parser do Runner repassa o `usage` de cada mensagem e não inventa valor.
  2. Conclusão **provisória** (caso B ou C do runbook, sem captura controlada ainda): o provedor não informa os tokens por mensagem no stream normal; por isso não houve correção de parser e a marca `não informado pelo provedor` cobre os passos zerados, sem alterar totais, custos nem sinais. Ver `docs/runbooks/openrouter-tokens-por-passo.md` (o resultado da captura é preenchido por quem opera a instância).

- **FA06 - Atalho para editar o agente em Chamadas, Detalhe da chamada e Candidatos à economia:**
  1. Em **Chamadas** (`CallRow`), a data continua sendo o link principal para o detalhe da chamada; o agente é um link inline secundário para `?agent=<uuid>` em `/projects/:projectId/settings/agents`, montado por `agentEditPath(projectId, agentId)` (`frontend/src/routes/paths.ts`) e renderizado por `AgentEditLink` (`frontend/src/components/agents/AgentEditLink.tsx`), e a versão segue em texto atenuado.
  2. No **Detalhe da chamada** (`UsageCallDetail`), `agent_name` do título é link; em **Candidatos à economia** (`GroupCard`), o nome do agente é link e **Ver chamadas** permanece como ação da linha.
  3. UUID ausente ou inválido (`null`, `column:<key>`, agente excluído ou chamada interna da plataforma) mantém o nome como texto, sem link (agentes excluídos e chamadas da plataforma).

## 7. Fluxos de Exceção e Erros
| Código / Status | Condição | Comportamento Esperado |
|---|---|---|
| `404 not_found` | Projeto ou `call_id` inexistente | Retorna erro de não encontrado. |
| `422 validation_error` | Filtro de data parcial (`from` sem `to`), `limit` fora de `1..200`, ou nota maior que `TRIAGE_NOTE_MAX` | Rejeita consulta ou triagem inválida. |

## 8. Regras de Negócio
- **RN01:** Passos de chamada (`UsageRecordStep`) registram apenas métricas numéricas (`tokens`, `text_chars`) e nome/alvo resumido das ferramentas (`MAX_TOOL_TARGET_CHARS = 200`), jamais armazenando prompts ou respostas completas.
- **RN02:** Chamadas sem uso (`state = "none"`) ficam fora do numerador e denominador dos 5 sinais de economia, garantindo que falta de telemetria não distorça diagnósticos.
- **RN04:** As ferramentas registradas por passo (`usage_record_steps.tools`) e as skills por execução (`agent_runs.skills_called`) foram a fonte da virada das ações e skills dos agentes (migração `0063`, janela de 90 dias com detalhe, só passos de coluna); a tela de consumo não ganha campo novo por isso. Para ajustar um agente depois da virada, a inspeção mostra o que ele chamou e o cadastro aceita a nova seleção de ações (UC013).
- **RN03:** A triagem por grupo armazena apenas a decisão atual (substituição idempotente), sinalizando quando o agente muda de versão depois da decisão.
- **RN04:** O resumo de comandos guarda só programa, subcomando e caminhos relativos; nenhum comando bruto, prompt, resposta ou conteúdo de arquivo é gravado.
- **RN05:** `tokens_reported` e `origin_split` são calculados na leitura/gravação a partir dos passos; passos não informados pelo provedor não mudam totais, custos nem os 5 sinais.

## 9. Contratos e Referências Técnicas
- **Endpoints / Tools / Comandos / Mensagens WS:** `GET /api/v1/projects/{project_id}/agent-calls`, `GET /api/v1/projects/{project_id}/agent-calls/{call_id}`, `GET /api/v1/projects/{project_id}/agent-call-groups`, `PUT /api/v1/projects/{project_id}/agent-call-groups/triage`.
- **Modelos / Tabelas Principais:** `usage_records`, `usage_record_steps`, `usage_triages` (e `candidates`/`triage`).
- **Arquivos de Referência no Código:** `backend/app/api/v1/agent_calls.py`, `backend/app/api/v1/agent_call_groups.py`, `backend/app/services/candidates.py`, `backend/app/services/candidate_signals.py`, `backend/app/services/triage.py`, `backend/app/services/usage.py`, `frontend/src/pages/UsageCallPage.tsx`, `frontend/src/components/usage/UsageCallDetail.tsx`, `frontend/src/components/usage/UsageCallList.tsx`, `frontend/src/components/usage/UsageCandidates.tsx`, `frontend/src/components/usage/UsageTriage.tsx`, `frontend/src/components/usage/labels.ts`, `backend/app/schemas/usage.py`, `runner/agentic_runner/tools/agent_output.py`, `runner/tests/test_agent_output_openrouter.py`, `docs/runbooks/openrouter-tokens-por-passo.md`, `specs/020-claude-usage-dashboard/contracts/usage-api.md`.
- **Specs e ADRs Relacionados:** `docs/adr/0be1387e-D1-esquema-da-migracao-0020.md`, `docs/adr/0be1387e-D1-estender-usage-records-e-criar-tabela-de.md`, `docs/adr/0be1387e-D3-contrato-do-runner-usage-steps-aditivo-n.md`, `docs/adr/0be1387e-D9-triagem-por-grupo-so-a-decisao-atual.md`, `docs/adr/f8e061c6-D1-resumo-de-comandos-pular-prefixos-e-most.md`, `docs/adr/f8e061c6-D2-pasta-corrente-dentro-do-comando-e-no-ag.md`, `docs/adr/f8e061c6-D3-origem-do-passo-capturada-pelo-runner-vi.md`, `docs/adr/f8e061c6-D5-exibicao-da-divisao-por-origem-na-api-e.md`, `docs/adr/f8e061c6-D6-passo-nao-informado-pelo-provedor-calcul.md`, `docs/adr/1cc2aba3-D9-virada-por-migracao-de-dados-com-acoes-e.md`.
