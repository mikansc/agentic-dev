# Especificação: Referências no handoff entre colunas

**Branch**: `040-handoff-references` | **Épico**: `3d19367b` (Referências no handoff entre colunas)

**Status**: Implementada. Este documento descreve o comportamento do código; os requisitos RF/RNF vêm do PRD do épico
e as decisões D1–D12 estão em `docs/adr/3d19367b-D*.md`.

## Resumo

O handoff entre colunas passa a carregar **referências** (apontadores, nunca conteúdo): arquivos alterados e lidos,
commits, link do PR e resultado de testes e lint. Toda coluna que consome handoff entrega **o handoff completo a todos
os seus agentes**, com as referências, sem configuração por coluna.

## Comportamento

### Produção

- O último agente de uma coluna produtora termina com o bloco `<handoff>`; o bloco aceita, além dos quatro textos,
  `files[{path, note}]` e `checks[{name, result, note}]` (D4).
- O Runner confere o formato e a existência dos arquivos (`git ls-files` mais o diff do sistema). Referência inválida usa a
  única nova tentativa já existente (`--resume`); se persistir, as referências do agente são descartadas com o aviso
  `handoff_refs_discarded`, sem derrubar a coluna (D4).
- O Runner levanta arquivos alterados, commits e PR; se não conseguir, o handoff segue sem as referências do sistema, com o
  aviso `handoff_system_refs_failed` (D2).
- O backend funde as referências do sistema, do agente e `card.pr_url` em uma função pura (`merge_refs`) antes de gravar
  a versão; a recuperação automática do texto nunca inventa referências (D3).
- Notas acima de 200 caracteres são cortadas, com o aviso `handoff_note_truncated`.

### Consumo

- Toda corrida de uma coluna com `handoff_consumes = true` recebe a versão mais recente da última outra coluna que
  produziu handoff, em qualquer ponto de partida: cadeia inteira, “Tentar novamente”, reinício de passo e Play (D5).
- Cada corrida grava `consumed_handoff_id`; o Runner informa `handoff_chars`, o tamanho da seção entregue (D9).
- A seção **Referências**, com a orientação de leitura, só entra no prompt quando há referências; handoffs antigos
  (`refs: null`) são entregues sem ela.
- Play ou reinício de passo `N > 0` sem handoff disponível falha o card com “Handoff indisponível: nenhuma coluna produziu
  handoff para este card.”
- O corte geral `MAX_CHAIN_CHARS` é mantido; quando aplicado, a corrida registra o aviso `handoff_truncated`.
- O handoff de conflito de merge também chega a todos os agentes.

### Edição

- A edição à mão e o MCP criam versão humana que **herda as referências** da última versão da coluna; `refs` enviado, no
  corpo ou dentro de `content`, é recusado com `422 handoff_refs_read_only` e mensagem em pt-BR (D7).

### Interface e textos (D8, D12)

- A ajuda de **Consome handoff**: “Todos os agentes da coluna recebem o handoff da última coluna que produziu, com as
  referências.” A descrição de `set_column_handoff` no MCP diz o mesmo.
- A aba **Handoff** mostra “Referências (N)”, recolhida e somente leitura (`contracts/ui.md`).
- Os avisos de corrida aparecem em pt-BR (ver `contracts/ui.md`).

### Acompanhamento (D9, D10)

- `GET /usage/handoff-metrics` agrega adoção, descartes, novas tentativas e tamanho da seção por coluna e período
  (`contracts/rest-api.md`).

## Fora do escopo

- Edição das referências por humanos ou MCP; conteúdo de arquivos, trechos, diffs ou logs nas referências.
- Ativação por coluna da entrega a todos os agentes.
- Painel de métricas na interface e runbook de ativação.

## Compatibilidade (RNF-05)

- Migração `0061`, aditiva e sem backfill; versões antigas são lidas com `refs: null`.
- Runner mínimo: protocolo 19 (`contracts/runner-protocol.md`).

## Contratos

- [`contracts/ui.md`](./contracts/ui.md)
- [`contracts/runner-protocol.md`](./contracts/runner-protocol.md)
- [`contracts/rest-api.md`](./contracts/rest-api.md)
- [`adr-0025-handoff-references.md`](./adr-0025-handoff-references.md)
