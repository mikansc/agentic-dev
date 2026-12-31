# ADR: Detecção de requisitos do PRD na leitura

## Contexto
O vínculo de requisitos nos cards deve aceitar só IDs detectados no PRD, sem texto livre, com estado vazio quando não houver nenhum. Hoje nada detecta IDs no PRD.

## Decisão
Calcular `requirement_ids` a partir do PRD com a regex `\b(RF|RNF|US)-\d+\b`, sem repetição e na ordem de aparição. Expor em `EpicRead` e usar a mesma função para validar vínculos novos na API de cards.

## Consequências
- Uma regra única para interface, REST e MCP, sem migração.
- Vínculos antigos fora da lista atual continuam como histórico.

## Alternativas
- Gravar os IDs na aprovação do PRD.
- Detectar só em linhas de definição.
- Detectar no frontend.