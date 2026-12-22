# Contract: Envelopes dos agentes técnico e gerador de cards

Mesmas regras do envelope do Discover (019, `contracts/agent-envelope.md`): bloco ```json``` na resposta final; inválido vira mensagem de texto (chat) ou falha do job (geração de cards). Os tipos `text` e `questions` do Discover valem no chat técnico sem mudança.

## Fechamento técnico (`TECH_CLOSE`)

```json
{
  "type": "decisions",
  "summary": "Resumo arquitetural em Markdown (obrigatório na rodada initial; opcional em review)",
  "decisions": [
    {
      "key": "D1",
      "title": "Sessões de chat técnico reaproveitam o Discover",
      "description": "…",
      "requirement_refs": ["RF-03", "US-02"],
      "repositories": ["api"],
      "cross_cutting": false,
      "tradeoffs": "…",
      "impacts": "…",
      "adr": "# ADR: …\n…"
    }
  ],
  "removed": ["D4"]
}
```

Regras:

- Rodada `initial`: `decisions` é a lista completa; chaves `D1…Dn` atribuídas pelo backend se ausentes ou repetidas.
- Rodada `review`: `decisions` contém só as que mudaram. Chave existente = nova versão; chave nova ou ausente = decisão nova. `removed` só aceita chaves existentes.
- Chave alterada fora do escopo da rodada → `changed_in_round_seq` = seq da rodada.
- `requirement_refs`: strings `^(RF|RNF|US)-\d+$` ou trecho citado do PRD (≤ 200 caracteres); vazio exige `cross_cutting: true`.
- `repositories` (opcional, `list[str] | None`): referências aos repositórios alterados pela decisão, resolvidas contra vínculos ativos do projeto sem diferenciar maiúsculas na precedência `alias` → `owner/repo` → pasta do workspace (aceitando `/` final) e deduplicadas por ID. Referência desconhecida ou de vínculo desvinculado falha o fechamento de forma atômica com `"Resposta de fechamento cita repositório desconhecido: <ref>"`, mantendo a rodada aberta. Omitido em projeto de um único repositório grava o único vínculo ativo; em projeto multi-repositório, omitido ou `[]` grava lista vazia (decisão conceitual de nível do projeto).
- `title`, `description`, `tradeoffs`, `impacts` não vazios; `adr` opcional.

## Geração de cards (`generate_cards`)

```json
{
  "type": "cards",
  "cards": [
    {
      "title": "Migração 0016: renomear deliveries para epics",
      "description": "Markdown com critérios de aceite",
      "repository": "api",
      "requirement_refs": ["RF-07"],
      "decision_keys": ["D2"]
    }
  ]
}
```

Regras:

- ≥ 1 card; `title` ≤ 300 caracteres.
- `repository` (opcional quando há um único repositório afetado; obrigatório quando há mais de um): referência a um repositório afetado do épico, resolvida sem diferenciar maiúsculas na precedência `alias` → `owner/repo` → pasta do workspace (aceitando `/` final) por `project_repositories.resolve_repository_ref`. Com um único repositório afetado, omitido ou em branco assume esse repositório implicitamente. Com mais de um repositório afetado, card sem `repository` falha a geração com `"Card sem repositório definido (<title>): informe repository entre <rótulos>"`. Referência desconhecida ou fora do conjunto afetado falha a geração atomicamente com `"Card cita repositório fora do épico: <ref>"`, deixando o épico em `prepare_failed` sem criar cards (`backend/app/services/epic_execution.py`, `backend/tests/test_epic_repositories.py::test_multi_repo_generation_rejects_missing_or_unaffected_repository_and_retries`).
- Cada card com ao menos um `requirement_refs` ou `decision_keys` (SC-002).
- `decision_keys` só de decisões não removidas do épico; chaves desconhecidas são descartadas com aviso no log.
- `scope=changed`: o prompt lista as decisões alteradas (com seus repositórios) e os cards existentes (com seu repositório); o agente não repete cards existentes.

## Prompt do Discover (fechamento do PRD)

O prompt do turno `close` passa a pedir requisitos numerados (`RF-NN`, `RNF-NN`) e histórias (`US-NN`) no PRD.
