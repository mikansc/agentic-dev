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
- `title`, `description`, `tradeoffs`, `impacts` não vazios; `adr` opcional.

## Geração de cards (`generate_cards`)

```json
{
  "type": "cards",
  "cards": [
    {
      "title": "Migração 0016: renomear deliveries para epics",
      "description": "Markdown com critérios de aceite",
      "requirement_refs": ["RF-07"],
      "decision_keys": ["D2"]
    }
  ]
}
```

Regras:

- ≥ 1 card; `title` ≤ 300 caracteres.
- Cada card com ao menos um `requirement_refs` ou `decision_keys` (SC-002).
- `decision_keys` só de decisões não removidas do épico; chaves desconhecidas são descartadas com aviso no log.
- `scope=changed`: o prompt lista as decisões alteradas e os cards existentes; o agente não repete cards existentes.

## Prompt do Discover (fechamento do PRD)

O prompt do turno `close` passa a pedir requisitos numerados (`RF-NN`, `RNF-NN`) e histórias (`US-NN`) no PRD.
