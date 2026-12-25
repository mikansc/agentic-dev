# ADR: Referências do handoff em coluna própria de `card_handoffs`

## Contexto
O handoff passa a carregar referências opcionais: arquivos com nota, commits, link do PR, testes e lint (RF-01).

Hoje `card_handoffs.content` guarda os quatro textos validados por `HandoffContent`. Esse schema é usado:
- na edição humana pela tela e pelo MCP;
- nas fixtures espelhadas entre Runner e backend;
- como alvo da recuperação automática por LLM (`normalize_handoff_output`).

As referências não são editáveis, são herdadas nas edições e nunca podem ser inventadas pela recuperação (RF-15, RNF-02).

## Decisão
- Criar a coluna JSON anulável `card_handoffs.refs`, validada por `HandoffRefs`: `files`, `commits`, `pr_url` e `checks`, cada arquivo com `group`, `change`, `previous_path`, `note` e `source`.
- Criar a coluna anulável `card_handoffs.agent_refs_status`: `accepted`, `discarded`, `absent` ou `recovered`.
- Tratar `NULL` como a única representação de “sem referências”.
- Manter `HandoffContent` inalterado.
- Fazer tudo na migração 0061, aditiva e sem backfill.

## Consequências
- Handoffs antigos continuam válidos e são lidos com `refs: null` (RNF-05).
- A recuperação automática não tem campo onde inventar referências.
- A tela e o MCP leem as referências por `CardHandoffRead`.
- As agregações de adoção usam `agent_refs_status` em SQL e o restante do JSON em Python.

## Alternativas
- **Chave `refs` dentro de `content`:** rejeitada. Mistura dados editáveis com herdados e expõe o campo ao LLM da recuperação.
- **Tabela `card_handoff_refs` normalizada:** rejeitada. Duplica linhas por versão imutável e nenhuma consulta exigida filtra por arquivo.