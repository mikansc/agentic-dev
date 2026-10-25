# Quickstart: Página de Configurações do Projeto

Guia de validação ponta a ponta. Detalhes de comportamento em [contracts/ui-settings-page.md](contracts/ui-settings-page.md) e [contracts/project-update-api.md](contracts/project-update-api.md).

## Pré-requisitos

- Ambiente de desenvolvimento da feature 005 funcionando (PostgreSQL via `docker-compose`, backend e frontend).
- Pelo menos dois projetos cadastrados, um deles com repositório no formato SSH (`git@github.com:acme/demo.git`).

## Testes automatizados

```bash
cd backend && pytest tests/test_projects.py
```

```bash
cd frontend && npx vitest run src/services/repoUrl.test.ts src/routes src/components/layout/Sidebar.test.tsx src/components/projects/ProjectSettingsForm.test.tsx
```

```bash
cd frontend && npx vitest run && npx tsc --noEmit
```

Esperado: tudo passa; os testes existentes não precisam de ajuste além do `Sidebar.test.tsx`, que ganha um item.

## Validação manual

1. **Acesso (US2)**: abra um projeto e clique em "Configurações", o último item da sidebar. Confira se a URL termina em `/settings`, o item fica destacado e o título da aba é "Configurações · <projeto> · Agentic Dev". Recolha a sidebar e passe o mouse no ícone: deve aparecer o tooltip "Configurações". Recarregue a página: deve continuar na mesma página.
2. **Troca de projeto (FR-003)**: com a página aberta, troque de projeto pelo seletor da navbar. A página de Configurações do outro projeto deve aparecer, com os dados dele.
3. **Editar (US1)**: altere o nome para `  Nome novo  ` e a descrição para duas linhas, e clique em Salvar. Deve aparecer "Alterações salvas", com o campo exibindo `Nome novo`. Sem recarregar, confira o nome na navbar, no seletor, em "Visualizar todos", no cabeçalho do projeto e no título da aba. Recarregue e confira se os valores persistiram, incluindo as quebras de linha.
4. **Validação**: apague o nome. Salvar deve ficar desabilitado e aparecer "Informe o nome do projeto.".
5. **Descartar**: edite os dois campos e clique em "Descartar alterações". Os valores salvos devem voltar.
6. **Descrição vazia**: apague a descrição e salve. Recarregue: o campo deve continuar vazio.
7. **Erro**: pare o backend, tente salvar e confira a mensagem de erro e os valores mantidos. Suba o backend de novo e salve com sucesso.
8. **Repositório (US3)**: tente digitar no campo Repositório: o valor não muda, mas é possível selecionar e copiar. Clique no botão de link: o GitHub abre numa nova aba e a aplicação continua na aba atual. No projeto SSH, o campo mostra `git@github.com:acme/demo.git` e o link abre `https://github.com/acme/demo`. O link do cabeçalho do projeto também deve abrir a URL web.
9. **Imutáveis (SC-005)**: depois de salvar, abra a página do Runner. O prefixo do token deve ser o mesmo, e o runner conectado deve continuar online.
