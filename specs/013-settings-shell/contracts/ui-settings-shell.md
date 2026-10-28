# UI Contract: Área de Configurações da Conta

**Feature**: [../spec.md](../spec.md) | **Data model**: [../data-model.md](../data-model.md)

O que a interface expõe ao usuário (endereços, rótulos, papéis acessíveis) e os testes Vitest que fixam cada ponto. Nenhum contrato de API muda.

---

## 1. Rotas

| Endereço | Resultado | FR |
|---|---|---|
| `/settings` | redireciona para `/settings/globals` com `replace` | FR-002 |
| `/settings/globals` | Configurações globais dentro da área | FR-003 |
| `/settings/tokens` | Tokens de acesso dentro da área | FR-004 |
| `/settings/users` | Usuários dentro da área (mensagem de sem permissão para quem não tem `users.manage`) | FR-005 |
| `/settings/<outro>` | redireciona para `/` | Edge case |
| `/tokens` | redireciona para `/` (catch-all) | FR-006 |
| `/projects/:id/settings` | inalterado; rótulo "Propriedades" | FR-022 |

**Testes** (`routes/AppRoutes.test.tsx`)
- `/settings` abre "Configurações globais" e `location.pathname === '/settings/globals'`; voltar no histórico não passa por `/settings`.
- `/tokens` e `/settings/foo` terminam no comportamento de `/` (abre o projeto recente).
- `/settings/tokens` mostra o cabeçalho "Tokens de acesso".
- `/settings/users` sem `users.manage` mostra a mensagem de sem permissão.

---

## 2. Sidebar de Configurações

- `<nav aria-label="Configurações">` com uma lista de links, nesta ordem: "Voltar ao dashboard", "Configurações globais", "Tokens de acesso", "Usuários" (só com `users.manage`).
- O link da tela atual tem `aria-current="page"`; "Voltar ao dashboard" nunca tem.
- "Voltar ao dashboard" tem `href="/projects/<selecionado>/board"` ou `href="/"` sem projeto selecionado.
- Controle de recolher igual ao da sidebar do projeto ("Recolher menu"/"Expandir menu", `aria-expanded`). Recolhida: só ícones, `title` e `aria-label` com o rótulo.
- A preferência é a mesma da sidebar do projeto.

**Testes** (`Sidebar.test.tsx`, `AppRoutes.test.tsx`)
- Ordem e rótulos com admin; "Usuários" ausente (`queryByRole('link', { name: 'Usuários' })` nulo) com membro.
- `aria-current` no item da tela atual.
- `href` de "Voltar ao dashboard" com recente e sem recente; clicar abre o Kanban do selecionado.
- Recolher nas Configurações e abrir um projeto ⇒ sidebar do projeto recolhida.

---

## 3. Sidebar do projeto

- Último item passa a ser "Propriedades" (mesmo ícone, mesmo `href` `/projects/<id>/settings`).
- Título da aba na página: "Propriedades · <projeto> · <instância>".

**Testes**: `Sidebar.test.tsx` (rótulo e `href`), `AppRoutes.test.tsx` (abre pela URL; `document.title`).

---

## 4. Navbar

- Sem link "Tokens de acesso" e sem link "Configurações globais" em qualquer tela.
- Seletor de projeto (`button` com `aria-label="Projeto atual: <nome>"`):
  - telas de projeto: projeto da URL (inalterado);
  - `/settings/*`: projeto selecionado (recente válido) ou "Nenhum projeto".
- `data-testid="runner-status"` e a pílula "Tempo real"/"Reconectando…" aparecem nas Configurações quando há projeto selecionado, e somem quando não há.

**Testes** (`Navbar.test.tsx`, `AppRoutes.test.tsx`, `ProjectSwitcher.test.tsx`)
- Nenhum link com nome "Tokens de acesso" ou "Configurações globais" na navbar.
- Com recente A: em `/settings/tokens`, rótulo "Projeto atual: A", runner presente, pílula presente; evento `RUNNER_STATUS` de A atualiza o botão.
- Sem recente (mesmo com projetos cadastrados): "Projeto atual: Nenhum projeto", sem runner e sem pílula.

---

## 5. Troca de projeto

| Origem | Ação | Resultado |
|---|---|---|
| `/settings/*` | escolher B no seletor | permanece no mesmo endereço; B no topo dos recentes; navbar e "Voltar ao dashboard" refletem B |
| `/settings/*` | escolher B no modal "Visualizar todos" | idem; modal fecha |
| tela de projeto | escolher B (seletor ou modal) | navega para a mesma seção de B (inalterado) |
| qualquer | criar projeto | navega para `/projects/<novo>/runner` com o token no estado do histórico (inalterado) |

**Testes** (`ProjectSwitcher.test.tsx`, `AllProjectsModal.test.tsx`, `AppRoutes.test.tsx`)
- Em `/settings/globals`, escolher B: `pathname` continua `/settings/globals`, rótulo vira "Projeto atual: B", `readRecent(...)[0] === B`.
- Em `/projects/A/pipelines`, escolher B: `pathname === '/projects/B/pipelines'`.
- Criar projeto a partir de `/settings/tokens`: abre a página do runner do novo projeto com o token.

---

## 6. Menu do avatar

- Itens, nesta ordem, para qualquer usuário: cabeçalho (nome e login), "Configurações" (`menuitem`, link para `/settings`), "Sair".
- Não existe mais o item "Usuários".

**Testes** (`UserMenu.test.tsx`)
- Admin e membro veem "Configurações" com `href="/settings"`, antes de "Sair".
- Nenhum `menuitem` "Usuários".
- Clicar em "Configurações" fecha o menu.

---

## 7. Configurações globais

- Sem o link "Usuários: quem pode entrar e a auditoria".
- Resto inalterado (somente leitura sem `settings.manage`).

**Teste**: `AppRoutes.test.tsx` (ou teste da página) — admin em `/settings/globals` não encontra link com esse texto no conteúdo principal.
