# ADR: Templates com destino projeto novo ou existente

## Contexto
`POST /projects/from-template` cria repositório e projeto num passo, com uma compensação que apaga o repositório se o registro falhar. O PRD pede também incluir o repositório criado num projeto existente, herdando os padrões do template só no novo vínculo (RF-03).

## Decisão
- Rota nova `POST /projects/{project_id}/repositories/from-template`, com os campos do template e `alias` opcional, devolvendo vínculo, repositório e avisos.
- `repo_provisioning` recebe a etapa de registro (projeto novo ou vínculo novo) dentro da mesma compensação.
- `project_defaults` do template mantém o nome e vale só para o novo vínculo.
- MCP `create_project_from_template` com `project_id` opcional; formulário de templates com escolha de destino.

## Consequências
- Uma falha antes do vínculo não altera o projeto; com avisos não fatais, o repositório é vinculado e os avisos aparecem.
- A paridade de `templateDraft.ts` com `contracts/repo-template-cases.json` fica intacta.

## Alternativas
- `target_project_id` em `ProjectFromTemplateCreate`: uma rota com duas respostas.
- Renomear `project_defaults`: quebra o contrato dos templates salvos.