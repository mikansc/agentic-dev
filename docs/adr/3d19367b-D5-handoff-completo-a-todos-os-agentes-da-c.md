# ADR: Entrega do handoff a todos os agentes da coluna consumidora

## Contexto
Hoje só o passo 0 recebe o handoff. A regra está no Runner (`build_card_prompt`, `step_index == 0`) e no backend (Play de passo N>0 sem handoff, `consumed_handoff_id` só na primeira corrida).

Na Review, o primeiro agente é o PR writer, enquanto quem lê o código são Mapeador, Corretor e Juiz. O PRD revoga a regra para todas as colunas consumidoras, sem configuração (RF-17, RF-18).

## Decisão
- Todo passo recebe o handoff completo, em qualquer ponto de partida: cadeia inteira, reinício de passo, Play e “Tentar novamente”.
- Cada corrida registra `consumed_handoff_id`.
- A seção “Referências” e a orientação de leitura só entram quando há referências.
- O corte geral `MAX_CHAIN_CHARS` é mantido.

## Consequências
- Efeito imediato em todos os quadros, inclusive para handoffs antigos, que são entregues sem a seção.
- Mais texto por passo e por turno.
- Play ou reinício de passo N>0 sem handoff passa a falhar com “Handoff indisponível”.
- O handoff de conflito também chega a todos os agentes.

## Alternativas
- **Só referências para os demais agentes:** rejeitada, porque tira pendências e riscos de quem revisa.
- **Ativação por coluna:** rejeitada, porque contraria a abrangência automática do PRD.