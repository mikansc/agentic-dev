# Contract: Envelope de resposta do agente de discover

O agente **sempre** termina o turno com um único objeto JSON, que pode estar dentro de um bloco <code>```json</code>. O backend (`services/discover_envelope.py`) procura o envelope em duas etapas:

1. o texto inteiro como JSON;
2. senão, o **último** bloco <code>```json … ```</code>.

Em seguida, valida o envelope com Pydantic.

## Tipos

```jsonc
// Resposta em texto (turno chat)
{ "type": "text", "text": "Markdown" }

// Perguntas que exigem decisão do usuário (turno chat)
{
  "type": "questions",
  "text": "Markdown opcional exibido acima do card",
  "questions": [
    {
      "question": "Enunciado completo, terminando com '?'",
      "header": "Rótulo curto (≤ 12 caracteres)",
      "multiSelect": false,
      "options": [
        { "label": "Opção A", "description": "Implicações", "recommended": true },
        { "label": "Opção B", "description": "Implicações" }
      ]
    }
  ]
}

// Fechamento (somente turno close)
{ "type": "prd", "title": "Título da Entrega", "objective": "1–3 frases", "prd": "Markdown do PRD" }
```

## Validação

| Regra | Se violada |
|---|---|
| `type` ∈ {`text`, `questions`, `prd`} | fallback |
| `text`: `text` não vazio | fallback |
| `questions`: de 1 a 4 perguntas; cada uma com `question` e `header` não vazios (`header` truncado em 12 para exibição), de 2 a 4 opções, `label` não vazio e único dentro da pergunta | fallback |
| `recommended`: opcional; se mais de uma opção vier marcada, só a primeira é considerada | normalizado |
| `prd` só é aceito em turno `close`, com `title`, `objective` e `prd` não vazios | turno `chat`: fallback; turno `close`: falha do fechamento |
| Turno `close` com envelope diferente de `prd` | falha do fechamento |

**Fallback** (turno `chat`): a saída bruta inteira vira uma mensagem `agent/text` (FR-010).

## Instruções do agente padrão (resumo do que `DEFAULT_DISCOVER_AGENT.prompt` exige)

- **Papel:** conduzir o refinamento de uma ideia de produto até um entendimento compartilhado, lendo o repositório (somente leitura) para basear as perguntas em fatos.
- **Rodadas:** trabalhar em rodadas, perguntando só o que já tem os pré-requisitos decididos. Toda decisão do usuário é feita via `questions`, nunca como pergunta em texto. Cada pergunta traz a opção recomendada marcada e as implicações nas descrições.
- **Fatos:** descobrir fatos no código por conta própria, sem perguntá-los ao usuário.
- **Formato:** usar `text` para sínteses, explicações e para o resumo final de entendimento.
- **Saída:** sempre responder com exatamente um envelope, sem texto fora dele.
- **Template de PRD** (usado quando for pedido o fechamento): `# <título>`, seguido das seções `## Problema`, `## Objetivos`, `## Usuários`, `## Escopo` / `## Fora de escopo`, `## Requisitos`, `## Critérios de aceite`, `## Decisões tomadas` e `## Questões em aberto`.

## Instrução de fechamento (`DISCOVER_CLOSE_INSTRUCTION`)

> O usuário encerrou o refinamento. Consolide toda a conversa num PRD seguindo o template das suas instruções. Liste em "Questões em aberto" o que não foi decidido. Responda apenas com o envelope `{"type":"prd","title":…,"objective":…,"prd":…}`.
