# Contrato de UI: página "Tokens de acesso"

**Rota**: `/tokens` (dentro de `AppShell`, fora do layout de projeto, como `/settings`)
**Acesso**: botão com ícone de chave (`KeyRound`, lucide-react) na navbar, ao lado da engrenagem, com
`aria-label="Tokens de acesso"`. Visível para todo usuário logado.
**Título da aba**: "Tokens de acesso · <nome da instância>" (`useDocumentTitle`).

## Conteúdo

1. **Cabeçalho**: "Tokens de acesso" + texto curto: "Use um token para conectar assistentes de IA ao Agentic
   Dev pelo servidor MCP. Veja o README para instalar." + botão **Gerar token**.
2. **Tabela** (dados de `GET /tokens`, React Query `['tokens']`): colunas Nome, Escopo ("Somente leitura" /
   "Leitura e escrita"), Prefixo (`agd_pat_Xk3f9Q…`), Criado em, Expira em ("Nunca" quando nulo), Último uso
   ("Nunca usado" quando nulo) e Estado (badge Ativo / Expirado / Revogado). Ação **Revogar** nos tokens
   ativos e expirados. Estado vazio: "Nenhum token gerado."
3. **Diálogo "Gerar token"** (`Modal` existente):
   - Nome (obrigatório, máx. 100).
   - Escopo: rádio "Somente leitura" / "Leitura e escrita", **sem padrão** (o usuário precisa escolher, FR-018).
   - Validade: select "30 dias" (pré-selecionado) / "90 dias" / "Sem expiração" (FR-019).
   - Erros 422/409 aparecem no campo.
4. **Diálogo "Token gerado"**: mostra o valor em campo somente leitura com botão **Copiar** e o aviso
   "Copie agora: este valor não será exibido de novo." Fechar invalida `['tokens']`.
5. **Diálogo "Revogar token"**: "Revogar o token <nome>? Clientes que usam este token perdem o acesso
   imediatamente." Botões Cancelar / Revogar.

## Arquivos

- `frontend/src/pages/TokensPage.tsx`, `frontend/src/components/tokens/{TokenList,CreateTokenDialog,TokenRevealDialog,RevokeTokenDialog}.tsx`
- `frontend/src/hooks/useTokens.ts`; `api.ts` (`listTokens`, `createToken`, `revokeToken`); `types/api.ts`
  (`PersonalToken`, `PersonalTokenIssued`, `TokenScope`)
- `paths.ts` (`TOKENS_PATH`, `TOKENS_LABEL`), `AppRoutes.tsx`, `Navbar.tsx`
- Styled Components apenas (constituição IV).

## Testes (Vitest + Testing Library)

`TokensPage.test.tsx`: lista com os três estados; gerar exige o escopo; validade padrão de 30 dias; o valor
aparece uma vez e some ao fechar; revogar chama `DELETE` e atualiza a lista. `Navbar.test.tsx`: o link de
tokens aponta para `/tokens`.
