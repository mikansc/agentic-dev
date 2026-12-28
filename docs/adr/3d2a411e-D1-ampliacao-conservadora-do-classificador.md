# ADR: Ampliação conservadora do classificador de fallback para limites por janela de horas e créditos de uso

## Contexto
O classificador em duas fases introduzido no épico `f80aaa16` (`runner/agentic_runner/fallback.py` e `backend/app/services/fallback_errors.py`) exige exclusão prévia de causas não elegíveis (Fase 1) seguida de casamento explícito em allowlist (Fase 2). Em produção, observou-se que mensagens emitidas pelas CLIs para janelas móveis de horas (como `5-hour limit` / `You've hit your limit · resets ...` / `limite de 5 horas`) e esgotamento de créditos de uso ou uso extra (`out of extra usage`, `usage credits`, `falta de créditos de uso`) não casavam com `hit (your)? (usage|rate|session|weekly|daily) limit` nem com `credit balance ...` / `out of credits`, impedindo o acionamento do fallback (`RF-02`).

## Decisão
1. Manter inalterados a Fase 1 (`EXCLUSION_PATTERNS`), os flags estruturais (`cancelled`, `permission_denied`, `verdict_error`, `connection_lost`, `environment_error`, `format_error`), a precedência entre categorias (`_REASON_PRIORITY`) e `strip_untrusted_agent_output` (`RF-03`).
2. Adicionar em `ALLOWLIST_PATTERNS["quota_or_rate_limit"]` nos dois módulos espelhados expressões qualificadas para:
   - **Janela de horas e limite com reset:** `\b\d+\s*[-\s]?\s*(?:hour|hr|h|hora)s?\s+(?:usage\s+|rate\s+|session\s+)?limit\b`, `\blimite\s+de\s+\d+\s*h(?:oras?)?\b`, `\byou(?:'ve|\s+have)\s+hit\s+your\s+(?:[\w-]+\s+){0,2}limit\b`, `\blimit\b[^\n]{0,60}\bresets?\s+(?:at|in)\b` e `\blimite\s+de\s+uso(?:\s+(?:atingido|excedido|esgotado))?\b`;
   - **Falta de créditos de uso / uso extra:** `\b(?:out\s+of|no\s+(?:remaining\s+|available\s+)?|insufficient|exhausted|depleted|lack(?:ing)?(?:\s+of)?)\s+(?:extra\s+)?(?:usage(?:\s+credits?)?|credits?)\b`, `\b(?:extra\s+)?usage\s+credits?\s+(?:are\s+|is\s+)?(?:exhausted|depleted|insufficient|empty|zero|unavailable|reached|exceeded)\b`, `\b(?:falta\s+de|sem)\s+cr[eé]ditos(?:\s+de\s+uso)?\b` e `\bcr[eé]ditos(?:\s+de\s+uso)?\s+(?:esgotados|insuficientes)\b`.
3. Registrar todos os casos novos (positivos e falsos-positivos rejeitados, como menções a `5 hours` ou `credits` fora de contexto de limite/esgotamento ou acompanhadas de `context_length_exceeded` / `policy violation`) em `contracts/fallback-cases.json` e `contracts/fallback-mirror-cases.json`, usando placeholders `{{NOME}}` sem nenhum literal de credencial (`RNF-01`).

## Consequências
- **Positivas:** cobertura imediata e uniforme das quedas reais por limite de 5 horas e créditos em cards do Kanban, Discover, refinamento técnico e geração de cards; paridade garantida por gate automatizado entre Runner e Backend.
- **Negativas / Riscos:** novas formulações textuais futuras de provedores continuam exigindo atualização explícita da tabela e da fixture de contrato.

## Alternativas
- **Casar qualquer ocorrência genérica de `limit` ou `credit`:** rejeitada por gerar falsos positivos em falhas de validação de negócio ou testes quebrados.
- **Alimentar `parser.output` livre na allowlist:** rejeitada por permitir que texto citado pelo próprio agente na resposta dispare fallback indevido.