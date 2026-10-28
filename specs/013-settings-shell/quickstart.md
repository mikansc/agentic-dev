# Quickstart: Área de Configurações da Conta

**Feature**: [spec.md](spec.md) | **Contrato**: [contracts/ui-settings-shell.md](contracts/ui-settings-shell.md)

## Pré-requisitos

- Branch `013-settings-shell` (a partir de `012-github-login`).
- Backend e frontend rodando como no `README.md` (login com GitHub configurado).
- Uma conta administradora (com `users.manage`) e uma conta membro.
- Pelo menos dois projetos, A e B.

## Verificação automatizada

```bash
cd frontend && npm run typecheck && npm test
```

Todos os testes passam, incluindo os listados no contrato.

## Verificação manual

1. **Entrada única** — Abra o Kanban de A. A navbar não tem os ícones de chave e engrenagem. Abra o menu do avatar: há "Configurações" acima de "Sair", e não há "Usuários".
2. **Redirecionamento** — Clique em "Configurações": o endereço é `/settings/globals`. Use o voltar do navegador: volta ao Kanban de A, sem passar por `/settings`.
3. **Sidebar** — Como admin, a sidebar mostra "Voltar ao dashboard", "Configurações globais", "Tokens de acesso" e "Usuários". Entre como membro: "Usuários" não aparece. Como membro, abra `/settings/users` pelo endereço: aparece a mensagem de sem permissão.
4. **Navbar mantém o projeto** — Em `/settings/tokens`, o seletor mostra A, com o botão do runner e "Tempo real". Pare e inicie o runner de A: o botão muda sem recarregar. Recarregue: continua A.
5. **Trocar sem sair** — Em `/settings/tokens`, escolha B no seletor: continua em `/settings/tokens` e a navbar passa a mostrar B. Repita pelo "Visualizar todos". Clique em "Voltar ao dashboard": abre o Kanban de B.
6. **Sem projeto recente** — Em uma janela anônima (sem recentes), faça login e abra `/settings/globals`: o seletor mostra "Nenhum projeto", sem runner e sem "Tempo real". "Voltar ao dashboard" leva a `/`.
7. **Recolher** — Recolha a sidebar nas Configurações e volte ao dashboard: a sidebar do projeto também está recolhida.
8. **Novo projeto** — Em `/settings/globals`, crie um projeto: abre a página do runner do projeto novo com o token.
9. **Endereços antigos** — Abra `/tokens`: vai para a página inicial.
10. **Propriedades** — Na sidebar do projeto, o último item é "Propriedades" e abre `/projects/<id>/settings`.
11. **Documentação** — `README.md` e `mcp-server/README.md` indicam menu do avatar → Configurações → Tokens de acesso.
