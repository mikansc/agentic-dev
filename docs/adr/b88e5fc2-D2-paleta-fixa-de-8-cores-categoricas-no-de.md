# ADR: Paleta fixa de 8 cores categóricas para tags de agentes no Design System

## Contexto
O Design System do Agentic Dev (`DESIGN.md`) reserva `Blueprint Cobalt` exclusivamente para foco/CTA primário e os quatro tons operacionais (`Stream Sky`, `Verified Mint`, `Caution Ochre`, `Crimson Alert`) para telemetria e estado do sistema — já empregados na própria listagem de agentes em `GlobalBadge` (`info`) e `CanWriteBadge` (`warning`). As tags de agentes precisam de cores legíveis da paleta fixa, atribuição automática na criação rápida e convivência limpa nos modos Lista e Grade.

## Decisão
- Adotar 8 chaves estáveis de cor (`slate`, `violet`, `indigo`, `teal`, `pink`, `fuchsia`, `coral`, `lime`) validadas no backend e mapeadas em `theme.colors.agentTag` no frontend com pares `{ text, background }` de contraste `>= 7:1`.
- Estender o primitivo de selos em `frontend/src/components/ui/badge.tsx` para renderizar tags com ponto colorido, tipografia `Inter` (`11px`) e ação acessível de remoção, sem criar `styled-components` fora de `components/ui/`.
- Atribuir automaticamente na criação sem cor explícita a chave da paleta com menor contagem de tags existentes, desempatando pela ordem declarada da paleta.
- Exibir todas as tags em `flex-wrap` no modo Lista e limitar a 4 tags visíveis + selo `+N` com `Tooltip` acessível no modo Grade.

## Consequências
- Conformidade integral com os 13 gates ESLint do Design System e contraste WCAG AA garantido sem escolha de hex arbitrário.
- Separação visual imediata entre tags categóricas, selos operacionais (`Global`, `pode gravar`), `HarnessBadge` monoespaçado e lista textual de `skills`.
- Cards no modo Grade mantêm altura previsível mesmo em agentes com muitas tags.

## Alternativas
- **Cores livres (hex arbitrário):** fora do escopo do PRD e sujeitas a baixo contraste ou colisão com sinais de erro/alerta.
- **Reuso dos 4 tokens `cardType`:** paleta curta demais (apenas 4 cores) para taxonomia de catálogo de agentes.