# Quickstart: Validar a busca de agentes

**Feature**: `specs/018-agent-search-field`

## Pré-requisitos

- Dependências do frontend instaladas (`cd frontend && npm install`).
- Para a validação manual: backend e frontend rodando (veja o `README.md` da raiz) e um projeto com
  agentes cadastrados (ex.: "Revisor", "Implementador", "Testador" e um "Revisão" sem modelo explícito,
  com a skill `speckit-plan` em um deles).

## Testes automatizados

```bash
cd frontend
npx vitest run src/components/agents src/components/projects   # busca de agentes + regressão da busca de projetos
npm run typecheck
npm test                                                          # suíte completa
```

Esperado: tudo verde. Os testes devem cobrir cada cenário de aceitação do spec (SC-004):

| Spec | O que verificar |
|---|---|
| US1-1 | "rev" deixa só "Revisor" (e "Revisão") |
| US1-2 | "REVISOR" e "revisor" dão o mesmo resultado |
| US1-3 | "revisao" encontra "Revisão" |
| US1-4 | apagar o termo (e pressionar `Esc`) restaura a lista completa |
| US1-5 | `api.listAgents` é chamado só uma vez durante a digitação |
| US2-1/2/3 | busca por skill, por trecho da descrição e por modelo |
| US3-1 | mensagem `Nenhum agente encontrado para "<termo>"` |
| US3-2 | projeto sem agentes: mensagem atual e nenhum `searchbox` |
| Edge | só espaços = vazio; excluir com bloqueio mostra o alerta no item visível; remontar com outro `projectId` limpa o termo |

Veja o contrato em [contracts/ui-agent-search.md](./contracts/ui-agent-search.md).

## Validação manual

1. Abra `/projects/<id>/agents`. O campo "Buscar agentes" aparece acima da lista.
2. Abra o DevTools na aba Network e digite `rev`. A lista é reduzida a cada tecla e **nenhuma**
   requisição nova a `/agents` aparece.
3. Digite `  REVISAO  ` (com espaços). "Revisão" aparece.
4. Digite `padrão`. Aparecem os agentes exibidos como "modelo padrão".
5. Digite `xyz123`. Aparece `Nenhum agente encontrado para "xyz123"`.
6. Pressione `Esc`. A lista completa volta.
7. Com um termo ativo, edite um agente visível para que ele deixe de corresponder e salve. Ele sai da lista.
8. Troque de projeto pelo seletor da navbar e volte para Agentes. O campo está vazio.
9. Em um projeto sem agentes, só aparece "Nenhum agente cadastrado ainda." e o campo não é exibido.
