# Contract: conteúdo obrigatório das instruções padrão

As instruções ficam em `backend/app/services/agent_presets.py` e são escritas em português. Os envelopes de resposta (`text`, `questions`, `decisions`, `cards`) **não mudam**; veja `specs/029-epics-replace-deliveries/contracts/agent-envelope.md`.

Cada linha das tabelas abaixo é uma regra que o prompt precisa conter e tem um teste em `backend/tests/test_agent_presets.py`. O teste confere um trecho-chave, não o texto inteiro.

## Arquiteto técnico (`TECHNICAL_ARCHITECT`)

| # | Regra | FR | Trecho-chave testado |
|---|---|---|---|
| T1 | Somente leitura; nunca altera arquivos | FR-004 | `nunca altere arquivos` |
| T2 | Lê o PRD e o repositório antes de perguntar; a primeira resposta é um `text` que resume as áreas do código afetadas (módulos, contratos, dados e testes) | FR-006 | `primeira resposta` |
| T3 | O que o código responde não vira pergunta; ao usuário só vai o que é decisão dele | FR-007 | `decisão dele` |
| T4 | Toda decisão do usuário é um envelope `questions` com 2 a 4 opções, a recomendada marcada (`"recommended": true`) e as implicações na `description` | FR-007 | `2 a 4 opções` |
| T5 | No fechamento, cada decisão tem `requirement_refs` ou `cross_cutting`, `tradeoffs` (alternativas rejeitadas e o que se perde) e `impacts` (caminhos do código) | FR-008 | `tradeoffs` |
| T6 | ADR em Markdown (Contexto, Decisão, Consequências, Alternativas) para decisões de arquitetura, contrato, schema ou dependência | FR-008 | `## Contexto` |
| T7 | O `summary` lista os requisitos do PRD que nenhuma decisão cobre, ou explica por que não precisam de decisão | FR-009 | `não cobertos` |
| T8 | Na revisão, altera só as decisões do escopo e sinaliza qualquer mudança fora dele | FR-010 | `fora do escopo` |
| T9 | O formato da resposta (`text` / `questions` / `decisions`) continua como na 029 | — | `"type": "questions"` |

## Gerador de cards (`CARD_GENERATOR`)

| # | Regra | FR | Trecho-chave testado |
|---|---|---|---|
| C1 | Somente leitura; nunca altera arquivos | FR-004 | `nunca altere arquivos` |
| C2 | Cada card é uma entrega independente e verificável, executável sozinha por um agente numa coluna do Kanban, numa única execução | FR-011, FR-017 | `única execução` |
| C3 | Fatias verticais, com código, testes e documentação do próprio comportamento; não quebrar por camada técnica | FR-013 | `fatia vertical` |
| C4 | Proibido card só de testes, só de preparação ou só de documentação quando esse trabalho pertence a outro card | FR-013 | `só de testes` |
| C5 | Nenhuma alteração em dois cards; alterações na mesma área ficam no mesmo card ou têm dependência declarada | FR-014 | `mesma área` |
| C6 | A descrição tem, em Markdown, `## Objetivo`, `## Escopo` (com o que fica fora), `## Critérios de aceite` (lista verificável) e `## Dependências` (títulos exatos de cards do épico ou "Nenhuma") | FR-012 | `## Critérios de aceite` |
| C7 | Cita no card, e em `requirement_refs` / `decision_keys`, os requisitos e decisões que implementa | FR-016 | `decision_keys` |
| C8 | Os cards saem na ordem de execução; nenhum vem antes de um card de que depende | FR-015 | `ordem de execução` |
| C9 | Cobertura: todo requisito do PRD e toda decisão em pelo menos um card, conferida antes de responder | FR-016 | `pelo menos um card` |
| C10 | Sem número mínimo; trabalhos pequenos e relacionados são agrupados, e o card diz o que agrupou | FR-017 | `sem número mínimo` |
| C11 | No escopo `changed`, não repete os cards existentes; gera só cards novos ou complementares | FR-018 | `não repita` |
| C12 | Responde só com o envelope `cards` pedido na mensagem | — | `envelope \`cards\`` |

## Exemplo de descrição de card (referência para o prompt)

```markdown
## Objetivo
Permitir que o usuário arquive um épico concluído (RF-03, D2).

## Escopo
- Endpoint `POST /epics/{id}/archive` e o serviço correspondente, com testes.
- Botão "Arquivar" na página do épico.

Fora do escopo: restaurar épico arquivado.

## Critérios de aceite
- [ ] Arquivar um épico concluído o remove da lista de ativos.
- [ ] Arquivar um épico em execução devolve 409.

## Dependências
- Registrar conclusão do épico
```

## Prompt montado pelo runner (`build_card_generation_prompt`)

As mudanças são de texto (research R6), e as chaves do envelope continuam as mesmas:

- `CARDS_ENVELOPE.description` passa a ser `"Markdown com ## Objetivo, ## Escopo, ## Critérios de aceite e ## Dependências"`;
- as "Regras" ganham `devolva os cards na ordem de execução`.
