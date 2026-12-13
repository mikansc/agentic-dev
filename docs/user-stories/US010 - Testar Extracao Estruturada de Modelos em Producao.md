# US010 - Testar Extração Estruturada de Modelos em Produção

## 1. Identificação e Enquadramento
- **ID:** US010
- **Épico / Domínio:** Autenticação, Usuários, Tokens e Configurações da Instância
- **Prioridade:** P2
- **Superfícies:** Interface Web (`/settings/globals` e `/settings/models`), API REST (`POST /api/v1/settings/structured-output/test`)
- **Casos de Uso Relacionados:** [UC009](../use-cases/UC009%20-%20Testar%20Extracao%20Estruturada%20de%20Modelo.md)

## 2. História de Usuário
> **Como** administrador da instância,
> **Quero** executar um teste diagnóstico rápido contra qualquer modelo elegível com Perfil de Provedor antes de adotá-lo na instância,
> **Para que** eu valide credenciais, compatibilidade de esquema JSON/Tools e latência sem esperar uma falha em card ou poluindo métricas de custo dos projetos.

## 3. Contexto e Motivação
- A recuperação automática de handoffs, PRDs, decisões técnicas e perguntas depende do `Instructor` + `LiteLLM` funcionando de fato contra o provedor configurado (`specs/034-structured-output-recovery`).
- Testar diretamente na UI de Configurações evita erros silenciosos por chave expirada ou modo incompatível.

## 4. Critérios de Aceitação (Dado / Quando / Então)
### CA01 - Diagnóstico bem-sucedido antes mesmo de salvar padrão global
- **Dado** um administrador em `/settings/globals` (selecionando candidato no dropdown) ou na linha de um modelo compatível em `/settings/models`,
- **Quando** aciona **Testar extração estruturada** (`POST /api/v1/settings/structured-output/test`),
- **Então** o backend resolve o modo efetivo (`auto` mapeado para `tools`, `json` ou `md_json` conforme provedor), executa uma sonda leve via `Instructor` (timeout de 15s) e exibe `ok: true`, provedor, modo efetivo, latência e tokens sem gravar `UsageRecord` em nenhum projeto.

### CA02 - Reporte sanitizado de erro de provedor ou timeout
- **Dado** uma credencial inválida, endpoint inacessível ou timeout de 15s no provedor externo,
- **Quando** a sonda falha,
- **Então** a resposta retorna `ok: false` com erro legível e qualquer token/segredo eventualmente contido em exceções é redigido antes de chegar à UI.

## 5. Regras e Restrições de Negócio
- **RN01:** O teste nunca cria registros em `usage_records` nem altera estatísticas de projetos.
- **RN02:** Modelos sem Perfil de Provedor vinculado ou de harness sem suporte estruturado (`agy`) são recusados com `422 validation_error` antes de fazer chamada externa.
- **RN03:** Acesso restrito a usuários com permissão `settings.manage` (`403 forbidden` para membros).

## 6. Cenários de Borda e Segurança
- **CB01 - Token do perfil corrompido ou chave Fernet incompatível:** Retorna `400 provider_profile_unavailable` orientando atualizar a credencial do perfil.

## 7. Definição de Pronto e Evidências de Referência
- **Critérios de Verificação:** Botão de teste em `/settings/globals` e `/settings/models`, exibição de modo/latência/tokens, zero gravação em `usage_records` e sanitização de erros.
- **Referências no Código:** `backend/app/api/v1/settings.py`, `backend/app/services/structured_output.py`, `backend/app/schemas/app_settings.py`, `frontend/src/components/settings/GlobalSettingsForm.tsx`, `frontend/src/components/settings/ModelCatalog.tsx`.
- **Specs e ADRs Associados:** `specs/034-structured-output-recovery/spec.md`, `specs/034-structured-output-recovery/adr-0021-structured-output-recovery.md`.
