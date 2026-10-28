# UI Contract: Navbar

**Feature**: `017-navbar-center-alignment` | **Componente**: `frontend/src/components/layout/Navbar.tsx`

A interface pública do componente não muda:
`Navbar({ status, onCreateProject, onViewAll })`. Este contrato descreve a estrutura e o
comportamento visual que os testes e as revisões devem garantir.

## Estrutura

```text
<header>                                    grid, 3 colunas
├── [esquerda]  Brand (link "/")            justify-self: start
├── [centro]    data-testid="navbar-center" flex, gap 12px (8px em ≤ 520px)
│   ├── ProjectSwitcher                     botão aria-haspopup="menu", title = nome completo
│   ├── Button "Novo projeto"               aria-label="Novo projeto"
│   └── RunnerStatusButton                  data-testid="runner-status" (só com projeto)
└── [direita]   data-testid="navbar-end"    flex, justify-self: end
    ├── Pill de conexão                     só com projeto
    └── UserMenu
```

A ordem dos três controles do centro é a de hoje (FR-008).

## Comportamento por largura

| Largura da viewport | Colunas da barra | Rótulos | Seletor | Centro do grupo |
|---|---|---|---|---|
| > 900px | `minmax(0,1fr) auto minmax(0,1fr)` | visíveis | 180px fixos | centro exato da barra |
| 521–900px | `minmax(0,1fr) auto minmax(0,1fr)` | ocultos (só ícones) | 180px fixos | centro exato da barra |
| ≤ 520px | `auto minmax(0,1fr) auto` | ocultos | até 180px, encolhe se faltar espaço | centro do espaço entre as laterais |

"Rótulos" são: nome da instância, "Novo projeto", "Runner online/offline" e "Tempo real/Reconectando…".

## Invariantes

1. Nenhum elemento se sobrepõe a outro em nenhuma largura (FR-003, SC-002).
2. Acima de 520px, mudar o nome da instância, o texto do `Pill` ou o projeto selecionado não move o
   grupo central (FR-004, SC-004).
3. O nome do projeto aparece em uma única linha. Se não couber, é cortado com "…" e o nome completo
   fica no atributo `title` do botão do seletor (FR-006, FR-007).
4. Um nome de instância longo é cortado com "…" e não invade a coluna central.
5. O menu suspenso do seletor abre abaixo do seletor, alinhado à esquerda dele, e fica dentro da
   viewport.
