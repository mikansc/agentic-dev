# ADR-0021: Recuperação e Normalização de Saídas Estruturadas Multi-Provedor

- **Status**: Proposto
- **Data**: 2026-11-28
- **Feature**: `034-structured-output-recovery` (Issue `#122`)

## Contexto

Os fluxos críticos do `agentic-dev` exigem saídas estruturadas estritas: `<handoff>{json}</handoff>` ao final de colunas produtoras no Kanban (`HandoffContent`) e envelopes JSON em Discover, Refinamento Técnico e Geração de Cards (`PrdEnvelope`, `DecisionsEnvelope`, `QuestionsEnvelope`, `CardsEnvelope`). A extração atual por regex falha secamente diante de desvios triviais (como omissão de `"risks": []` ou cercas Markdown malformadas), desperdiçando execuções completas — especialmente com provedores alternativos configurados via `ProviderProfile`.

Ao mesmo tempo, parte das instâncias opera apenas com autenticação local da CLI `claude` no `runner` (sem chaves de API no `backend`), enquanto outras utilizam múltiplos provedores de nuvem ou locais.

## Decisão

1. **Recuperação em duas camadas sem acoplar Pydantic ao `runner`**:
   - **No `runner` (Frente B, stdlib apenas)**: quando `extract_handoff` falhar no último passo de coluna produtora e houver sessão retomável (`session_id`, sem `command` próprio), executar no máximo **1 retry `--resume`** estritamente somente leitura (`WorkspaceGuard`). Persistindo inválido, preservar `commit_hash`/`pr_url` e enviar o output bruto (`handoff=None` + warning `handoff_unparsed`) ao `backend`.
   - **No `backend` (Frente A, `instructor` + `litellm`)**: serviço genérico `structured_output` usando `instructor.from_litellm(acompletion)` com contrato discriminado `ExtractedResult[T] | UnrecoverableOutput`, `temperature=0`, `max_retries=2` e timeout de `30s` para recuperar `HandoffContent` pendente, `PrdEnvelope`, `DecisionsEnvelope`, `CardsEnvelope` e tentativas explícitas de JSON inválidas no `Chat` de Discover (somente em falhas estruturais, nunca após falha de regra de domínio).

2. **Evolução do esquema (`0030_structured_output_recovery`)**:
   - `provider_profiles`: adicionar `provider` (`ProviderKind`: `anthropic` default, `openai`, `gemini`, `deepseek`, `openrouter`, `ollama`, `openai_compatible`) e tornar `base_url` opcional (`NULL`) para os 5 provedores de nuvem com endpoint oficial padrão (mantendo obrigatória para `ollama` e `openai_compatible`). Bloquear troca de `anthropic` para outro provedor enquanto houver modelos `claude` vinculados.
   - `model_catalog`: adicionar `instructor_mode` (`auto` default, `tools`, `json`, `md_json`) e permitir `harness = "litellm"` (exclusivo para API do `backend`, exigindo perfil e bloqueado em `Agent`), mantendo `harness` imutável após criação.
   - `app_settings`: adicionar `structured_output_model_id` (`FK model_catalog.id ON DELETE SET NULL`), tratado como "em uso" na exclusão/edição de modelos e limpo em `POST /settings/reset`. Na ausência dele, o `backend` faz fallback para o modelo+perfil do próprio agente ou permanece inativo.
   - `discover_turns`: adicionar `envelope_normalized` (`Boolean`, default `false`) para auditoria persistente em turnos recuperados (`FR-014`).
   - `usage_records`: adicionar `UsageSource.BACKEND` (`"backend"`) com estágio `structured_fallback` para rastrear chamadas do `backend` por projeto/épico.

3. **Protocolo WebSocket `v9` mantido**:
   - Nenhuma mensagem nova obrigatória nem desconexão `4426`; envelopes contam com normalização imediata no deploy do `backend` e a cadeia completa de handoff ativa conforme os runners atualizam.

## Consequências

- **Positivas**: Elimina retrabalho por falhas formais de JSON sem inventar conteúdo; preserva `commit_hash` mesmo em falhas reais de handoff; reaproveita criptografia Fernet, catálogo de preços e dashboard de consumo; habilita fundação limpa (`complete_structured`) para futuras tarefas leves do `backend`.
- **Trade-offs**: Adiciona `instructor` e `litellm` ao `backend` (mitigado por desativar telemetria do LiteLLM e encapsular chamadas num único módulo de serviço com timeout curto).

## Alternativas Consideradas

- **SDKs separados sem `litellm`**: menor árvore transitiva, porém descartado para unificar roteamento multi-provedor (`Anthropic`, `OpenAI`, `Gemini`, `DeepSeek`, `OpenRouter`, `Ollama`, `Custom`) sob uma única abstração.
- **Bump para protocolo `v10` com corte seco `4426`**: desnecessário porque os campos de `AgentRunFinished` e `JobFinished` na `v9` já acomodam o fluxo completo sem incompatibilidade.
- **Extração forçada sem `UnrecoverableOutput`**: descartada pelo risco de fabricar PRDs, decisões ou cards quando a resposta bruta do agente estiver vazia ou for uma recusa.
