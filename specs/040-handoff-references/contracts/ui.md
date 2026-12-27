# Contrato: Interface

Épico 3d19367b, decisões D8 e D12. Os componentes seguem o Design System de `frontend/src/components/ui/` e os tokens de
`frontend/src/styles/theme.ts`. Todos os textos ficam em português do Brasil.

## Configuração de colunas (`components/settings/PhaseFormModal.tsx`)

- A chave **Consome handoff** tem a ajuda (`HELP_CONSUMES`, em `components/boards/handoff.ts`):
  “Todos os agentes da coluna recebem o handoff da última coluna que produziu, com as referências.”
- A chave **Produz handoff** mantém: “Ao terminar, a coluna gera um resumo com decisões, pendências e riscos.”
- O texto não diz mais que só o primeiro agente recebe o handoff.

## Aba Handoff (`components/runs/CardHandoff.tsx`, `HandoffReferences.tsx`)

- “Referências (N)”: botão que recolhe e expande a seção, fechada por padrão. `N` soma arquivos, commits, o PR e os
  checks. Sem referências, a seção não aparece.
- Grupos: **Alterados**, **Lidos e relevantes**, **Commits**, **Pull request** e **Testes e lint**. Cada item mostra a nota
  e, no arquivo, o selo `criado`, `removido` ou `renomeado` e o caminho anterior.
- Resultado dos checks: `passou`, `falhou` ou `não executado`, com o selo “informado pelo agente”.
- As referências são somente leitura. Ao editar, o aviso “As referências desta versão serão mantidas na nova versão; só os
  textos são editáveis.” aparece quando a versão tem referências.

## Avisos da corrida (`components/runs/AgentRunList.tsx`, `WARNING_TEXT`)

| Código | Texto |
| --- | --- |
| `handoff_truncated` | O handoff recebido era longo demais e foi truncado no prompt. |
| `handoff_retried` | O bloco de handoff precisou ser corrigido em uma retomada somente leitura no runner. |
| `handoff_unparsed` | O bloco de handoff não pôde ser lido diretamente no runner e foi encaminhado à plataforma. |
| `handoff_normalized` | O handoff foi normalizado automaticamente pela plataforma. |
| `handoff_system_refs_failed` | Não foi possível levantar arquivos, commits e PR do card; o handoff seguiu sem as referências do sistema. |
| `handoff_refs_discarded` | As referências informadas pelo agente foram descartadas; o handoff seguiu com o texto e as referências do sistema. |
| `handoff_note_truncated` | Notas das referências do agente acima de 200 caracteres foram cortadas. |

O `detail` do aviso, quando existe, aparece entre parênteses ao lado do texto. A corrida mostra “Recebeu handoff de
`<coluna>` (v`N`)” em todos os agentes que o receberam.

## Falhas de entrega

Play ou reinício de passo `N > 0` em coluna consumidora sem handoff falha o card com “Handoff indisponível: nenhuma
coluna produziu handoff para este card.”, exibido como erro do card.

## Edição recusada

Enviar `refs` na criação de versão humana devolve `422 handoff_refs_read_only`, com a mensagem “As referências do handoff
não são editáveis; a nova versão mantém as da versão anterior.”
