# Contract: agentes padrão das etapas do projeto

Nenhum endpoint, evento ou mensagem do protocolo do runner muda. O que muda é o **estado observável** dos endpoints e tools que já existem.

## `POST /api/v1/projects` (criar projeto)

Resposta sem mudança. Depois da criação:

- `GET /api/v1/projects/{id}/agents` lista **Discover**, **Arquiteto técnico** e **Gerador de cards**, com `can_write=false`, `command=null` e descrição e prompt preenchidos.
- `GET /api/v1/projects/{id}/pipeline` devolve um passo em cada uma das chaves `discover`, `technical` e `card_generation`, cada um com o agente padrão daquela etapa.

```json
{
  "discover":        [{"agent": {"name": "Discover"}, "chain_previous": false}],
  "technical":       [{"agent": {"name": "Arquiteto técnico"}, "chain_previous": false}],
  "card_generation": [{"agent": {"name": "Gerador de cards"}, "chain_previous": false}]
}
```

As tools MCP `create_project`, `list_agents` e `get_pipeline` refletem o mesmo estado, sem mudança de assinatura.

## Primeiro uso de uma etapa sem agente

`start_technical_refinement` e a geração de cards na aprovação do épico aplicam a regra de [data-model.md](../data-model.md#semear-a-etapa-ensure_stage_default):

| Situação | Antes (029) | Agora (030) |
|---|---|---|
| Etapa técnica vazia, "Arquiteto técnico" incompatível no projeto | `409 discover_agent_missing` | cria e liga "Arquiteto técnico (padrão)" |
| Etapa de cards vazia, "Gerador de cards" com escrita no projeto | liga o agente de escrita | cria e liga "Gerador de cards (padrão)" |
| Os dois nomes existem e são incompatíveis | (n/a) | `409 discover_agent_missing` com mensagem da etapa |
| Etapa já configurada | usa o configurado | usa o configurado |

## Migração `0018_default_epic_agents` (dados)

| Estado antes | Estado depois |
|---|---|
| Projeto sem passo `technical` / `card_generation` | passo criado com o agente padrão, conforme a regra da etapa |
| Projeto com passo configurado pelo usuário | sem mudança |
| Agente padrão com o prompt exatamente igual ao antigo | prompt novo, `version + 1` |
| Agente padrão com o prompt editado | sem mudança |

`downgrade` é no-op. A migração é idempotente: rodar de novo não cria passos nem troca prompts.
