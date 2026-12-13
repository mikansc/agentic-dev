# ADR: Badge $dot e $pulse

## Contexto
O status de conexão do Runner usa `StatusDotBadge` com um styled local que acrescenta padding, raio de pílula e fundo. O `Badge` já é a pílula do design system, mas não tem ponto nem pulso.

## Decisão
Adicionar `$dot` e `$pulse` ao `Badge`. O ponto usa `currentColor`, acompanha o tom e tem 7px; o pulso reutiliza o keyframe existente e respeita `prefers-reduced-motion`. O Runner usa `Badge $dot`.

## Consequências
O styled local desaparece; o selo de conexão continua anunciado por `role='status'` e `aria-label`. O pulso fica reutilizável por outros selos sem novo mecanismo de animação.

## Alternativas
- Estender `StatusDotBadge` com moldura: duplicaria a API do `Badge`; rejeitado.
- Manter o styled local: viola RF-01; rejeitado.
- Ponto com tamanho configurável: sem uso; rejeitado.