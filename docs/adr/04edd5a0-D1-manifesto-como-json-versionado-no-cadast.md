# ADR: Manifesto de contexto como documento JSON versionado no agente

## Contexto
O PRD tira a memória entre agentes da coluna e a coloca no cadastro do agente. O manifesto precisa ser versionado com o agente (RF-01), congelado por execução (RNF-06) e consultado para validar cadeias (RF-13) e emitir alertas (RF-14). O agente já tem `EXECUTION_FIELDS`, que sobe a versão, e `snapshot()`, que congela o agente por execução.

## Decisão
Criar a coluna `agents.context_manifest` (JSONB), validada por `ContextManifest` (Pydantic, `schema_version` 1), com as seções `read` (card, épico, escopo e campos padrão, extras assinados) e `produce` (campos padrão e extras com `key`, `description` e `max_chars`). O campo entra em `EXECUTION_FIELDS` e em `snapshot()`. Agentes novos nascem com o padrão do RF-02.

## Consequências
- Editar o manifesto sobe a versão do agente e fica registrado em cada execução pelo snapshot.
- As validações cruzadas rodam em Python sobre os agentes do quadro (ou de todos os projetos, para agentes globais).
- Uma mudança futura de forma exige subir `schema_version` e migrar os dados.
- A escolha de campos padrão lidos permite os ajustes finos pós-virada sem mudança de código.

## Alternativas
- **Tabelas normalizadas por leitura e extra:** integridade no banco, mas versionamento e snapshot mais caros.
- **Manifesto no passo da cadeia:** reacoplaria ao quadro e contraria o objetivo do PRD.