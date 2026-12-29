# UC009 - Testar Extração Estruturada de Modelo

## 1. Visão Geral
- **ID:** UC009
- **Domínio:** Configurações da Instância, Provedores e Modelos
- **Objetivo:** Executar uma sonda diagnóstica real contra um modelo do catálogo com Perfil de Provedor vinculado via `Instructor` + `LiteLLM`, validando credenciais, modo efetivo de extração, tokens e latência sem gravar consumo em projetos.
- **Superfícies de Acesso:** Interface Web (`/settings/globals` ao lado do seletor de modelo padrão e `/settings/models` por linha do catálogo), API REST (`POST /api/v1/settings/structured-output/test`).

## 2. Atores e Permissões
- **Ator Principal:** Administrador (com permissão `settings.manage`).
- **Atores Secundários:** Provedor LLM configurado no Perfil de Provedor.
- **Pré-condições de Permissão:** Exige permissão `settings.manage` (`403 forbidden` sem ela).

## 3. Pré-condições
- Modelo selecionado existe no catálogo (`model_catalog`), possui `supports_structured_output = true` (`claude` ou `litellm`) e tem um Perfil de Provedor válido vinculado com token decifrável.

## 4. Pós-condições
- **Em caso de sucesso:** Resultado diagnóstico retornado com `ok: true`, `provider`, `model_identifier`, `effective_mode` (`tools`, `json` ou `md_json`), `latency_ms`, `input_tokens` e `output_tokens`. Nenhum `UsageRecord` é gravado no banco.
- **Em caso de falha:** Retorna resultado com `ok: false` e mensagem de erro sanitizada (ou erro de validação/domínio antes da chamada), sem vazar segredos.

## 5. Fluxo Principal
1. Na página `/settings/globals` (antes ou depois de salvar o modelo selecionado) ou na linha do modelo em `/settings/models`, o administrador clica em **Testar extração estruturada** (ou **Testar**).
2. O frontend envia `POST /api/v1/settings/structured-output/test` com `{model_id}`.
3. O backend resolve o modelo, verifica suporte a saída estruturada e decifra a credencial do Perfil de Provedor associado.
4. O serviço `structured_output.probe_structured_output` determina o modo efetivo (`auto` mapeado por provedor: `tools` para Anthropic/OpenAI, `json` para Gemini/DeepSeek/Ollama, `md_json` para OpenRouter/OpenAI Compatible — ou modo explícito do modelo) e executa uma chamada leve de extração estruturada via `Instructor` + `LiteLLM` (timeout de 15s).
5. O backend mede latência e tokens e retorna `StructuredOutputTestResult` sem gravar consumo em nenhum projeto.
6. A interface exibe o resumo do diagnóstico (status, modo efetivo, tokens e latência) logo abaixo do controle acionado.

## 6. Fluxos Alternativos
- **FA01 - Teste antes de salvar em `/settings/globals`:**
  1. O administrador escolhe um modelo no dropdown de modelo padrão de normalização e aciona o teste imediatamente para validá-lo antes de clicar em salvar configurações globais.

## 7. Fluxos de Exceção e Erros
| Código / Status | Condição | Comportamento Esperado |
|---|---|---|
| `403 forbidden` | Usuário sem `settings.manage` | Recusa execução do diagnóstico. |
| `404 not_found` | `model_id` inexistente | Informa modelo não encontrado. |
| `422 validation_error` | Modelo sem Perfil de Provedor vinculado ou harness sem suporte a saída estruturada (`agy` ou `codex`) | Recusa diagnóstico antes de chamar o provedor. |
| `400 provider_profile_unavailable` | Token do perfil não pode ser decifrado | Retorna erro genérico orientando reinformar o token do perfil. |
| `200 OK` (`ok: false`) | Falha de rede, timeout (15s) ou recusa do provedor LLM | Retorna `ok: false` com `error` sanitizado sem expor credenciais. |

## 8. Regras de Negócio
- **RN01:** O diagnóstico nunca grava registros em `usage_records` nem altera estatísticas de projetos.
- **RN02:** Qualquer ocorrência de segredo/token em exceções de provedor é redigida antes de compor a resposta.

## 9. Contratos e Referências Técnicas
- **Endpoints / Tools / Comandos / Mensagens WS:** `POST /api/v1/settings/structured-output/test`.
- **Modelos / Tabelas Principais:** `model_catalog`, `provider_profiles`.
- **Arquivos de Referência no Código:** `backend/app/api/v1/settings.py`, `backend/app/services/structured_output.py`, `backend/app/schemas/app_settings.py`, `frontend/src/components/settings/GlobalSettingsForm.tsx`, `frontend/src/components/settings/ModelCatalog.tsx`.
- **Specs e ADRs Relacionados:** `specs/034-structured-output-recovery/spec.md`, `specs/034-structured-output-recovery/adr-0021-structured-output-recovery.md`.
