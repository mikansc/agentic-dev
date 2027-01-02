# ADR: Entrega do contexto técnico ao agente via protocolo v18 e registro discreto na conversa

## Contexto
O agente técnico precisa receber notas livres, arquivos Markdown e links na abertura do refinamento e em qualquer sessão nova (recomeço da conversa, troca de máquina/modelo/perfil, fallback ou perda de sessão na CLI), enquadrados como material de referência e sem serem enviados ao agente gerador de cards. Além disso, o início deve ser recusado se o usuário só tiver runners incapazes de injetar esse contexto, e a conversa deve exibir uma indicação discreta de leitura (inclusive quando houver apenas notas livres) fora do histórico `render_transcript`.

## Decisão
1. Renderizar o contexto pré-refinamento técnico no backend (`render_epic_technical_context`) com delimitadores determinísticos para notas livres, arquivos e links e instruções explícitas de material de referência, preenchendo `DISCOVER_DISPATCH.idea_context` em turnos de conversas `IdeaKind.TECHNICAL` cujo épico possua contexto.
2. Reutilizar `IDEA_CONTEXT_PROTOCOL_VERSION` (`v18`) em `check_discover_ready` e `dispatch_discover_turn` quando o épico tiver notas, arquivos ou links, retornando `409 runner_outdated` com mensagem específica em `pt-BR` caso apenas runners `< v18` estejam conectados (épicos sem contexto não exigem `v18`).
3. Registrar na abertura de `start_technical` (após `tech_start_message`) uma `DiscoverMessage(author=SYSTEM, kind=CONTEXT)` com `body` gerado por `context_read_summary(..., has_notes=bool(notes))` (ex.: `"Contexto lido: notas livres"` ou `"Contexto lido: notas livres, 2 arquivos e 1 link"`) e `payload` contendo apenas flag de notas e metadados de arquivos/links.
4. Manter `epic_execution.generation_context` e `EPIC_DISPATCH` sem qualquer campo do contexto pré-refinamento técnico.

## Consequências
- Compatibilidade imediata com toda máquina conectada no protocolo `v18+`, pois `build_discover_prompt` no `agentic-runner` já injeta `idea_context` após `render_technical_context` apenas quando `with_context=True` (`session_id is None`).
- `render_transcript` ignora mensagens `author=SYSTEM`, evitando duplicar ou vazar a linha de leitura para o modelo, e `restart_from` preserva a linha `seq=2` por cortar apenas a partir de respostas `author=AGENT`.
- Na reabertura de produto e confirmação de novo PRD, a conversa técnica antiga continua arquivada com sua linha `CONTEXT` histórica, e a nova conversa nasce apenas com a indicação do contexto confirmado na nova abertura.

## Alternativas
- **Criar novo campo `epic_technical_context` no `DISCOVER_DISPATCH` com protocolo `v26`:** descartada por invalidar runners `v18`–`v25` já capazes de posicionar `idea_context` no ponto exato do prompt.
- **Injetar notas livres no `tech_start_message`:** descartada por acoplar notas ao texto da mensagem inicial e impedir tratamento uniforme de visibilidade e reentrega.