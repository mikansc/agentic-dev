# Inventário de componentes raiz

Classificação dos **72 exports visuais** dos 17 módulos de `frontend/src/components/ui/` em **raiz** (vira componente no Penpot) e **interna** (sub-parte desenhada dentro do pai ou `reuse` de outro componente).

Critério: é raiz quem o designer arrasta para montar uma tela. Sub-partes que só fazem sentido dentro de um pai (`Th`, `Td`, `Backdrop`, `MenuAnchor`…) ficam internas. `reuse` marca componentes visualmente idênticos a outro (ex.: `ButtonLink` reusa `Button`).

## Resumo

- **Raízes:** 60 (viram componentes Penpot; incluem 3 wrappers `reuse` — `ButtonLink`, `Muted`, `CopyButton`).
- **Internas:** 12 (sub-partes que **não** viram componente: `SmartLink`, `RouteTabs`, `TabList`, `TabPanel`, `DropdownSeparator`, `MenuAnchor`, `Backdrop`, `Th`, `Td`, `SortableTh`, `TableContainer`, `ToastProvider`).

## Por módulo

### `layout` — 9 raízes
| Export | Classe | Racional |
|---|---|---|
| `Stack` | raiz | Container auto-layout vertical (variante de `gap`/`align`). |
| `Row` | raiz | Container auto-layout horizontal (variante de `gap`/`justify`/`wrap`). |
| `PageContainer` | raiz | Container central de página (max-width 1280). |
| `Panel` | raiz | Superfície com borda/raio/padding. |
| `InsetCard` | raiz | Card embutido (surface, interactive). |
| `DividedSection` | raiz | Seção com divisor superior. |
| `PageTitle` | raiz | `h1` no teto de 20px. |
| `PageHeader` | raiz | Cabeçalho de página composto. |
| `SectionHeader` | raiz | Cabeçalho de seção (`h2`/`h3`). |

### `list` — 2 raízes
| Export | Classe | Racional |
|---|---|---|
| `PlainList` | raiz | Lista reset (divided/bordered/inline). |
| `BulletList` | raiz | Lista com marcadores. |

### `typography` — 4 raízes
| Export | Classe | Racional |
|---|---|---|
| `Text` | raiz | Texto base (size/tone/weight/mono). |
| `Muted` | reuse | Especialização de `Text` (`sm`/`muted`). |
| `InlineCode` | raiz | Código inline mono. |
| `ErrorText` | raiz | Texto de erro em `danger`. |

### `markdown` — 1 raiz
| Export | Classe | Racional |
|---|---|---|
| `Markdown` | raiz | Bloco de markdown renderizado (modelado como texto rico simplificado). |

### `data-display` — 7 raízes
| Export | Classe | Racional |
|---|---|---|
| `EmptyState` | raiz | Estado vazio com ícone/título/ação. |
| `LoadingState` | raiz | Estado de carregamento (spinner + texto). |
| `DescriptionList` | raiz | Lista de descrição (rows/grid/inline). |
| `CodeBlock` | raiz | Bloco de código mono com scroll/wrap. |
| `Disclosure` | raiz | `<details>` com resumo (sm/md). |
| `Avatar` | raiz | Avatar circular (sm/md/lg). |
| `ProgressBar` | raiz | Barra de progresso. |

### `button` — 7 raízes (+1 interna)
| Export | Classe | Racional |
|---|---|---|
| `Button` | raiz | — |
| `ButtonLink` | reuse | Reusa `Button`. |
| `IconLink` | raiz | — |
| `DragHandle` | raiz | — |
| `ResetButton` | raiz | — |
| `CopyButton` | reuse | Reusa `Button` + estados de cópia. |
| `CopyableCode` | raiz | Bloco mono + `CopyButton`. |
| `SmartLink` | interna | Sem estilo próprio. |

### `form` — 11 raízes
| Export | Classe | Racional |
|---|---|---|
| `Input` | raiz | Campo de texto (`mono`). |
| `TextArea` | raiz | Área de texto (`mono`). |
| `Select` | raiz | Select nativo (sm/md, fullWidth). |
| `SearchInput` | raiz | Input de busca com limpar. |
| `Label` | raiz | Rótulo de campo. |
| `Fieldset` | raiz | Agrupador com legenda. |
| `FormGrid` | raiz | Grid de formulário (2/3 colunas). |
| `CheckboxField` | raiz | Checkbox + rótulo. |
| `RadioField` | raiz | Radio + rótulo (selected). |
| `SwitchField` | raiz | Switch + rótulo. |
| `ChoiceCard` | raiz | Cartão de escolha (selected/tone/disabled). |

### `segmented` — 1 raiz
| Export | Classe | Racional |
|---|---|---|
| `SegmentedControl` | raiz | Grupo de opções segmentado (ativo). |

### `tabs` — 1 raiz (+3 internas)
| Export | Classe | Racional |
|---|---|---|
| `Tabs` | raiz | Conjunto de abas (ativo). |
| `RouteTabs` | interna | Reusa a estrutura de `Tabs` (dirigido por URL); não vira componente. |
| `TabList` | interna | Sub-parte de `Tabs`. |
| `TabPanel` | interna | Sub-parte de `Tabs`. |

### `dropdown` — 3 raízes (+1 interna)
| Export | Classe | Racional |
|---|---|---|
| `Popover` | raiz | Superfície flutuante (align/maxHeight/width). |
| `DropdownItem` | raiz | Item de menu (danger). |
| `DropdownMenu` | raiz | Menu composto (Popover + itens). |
| `DropdownSeparator` | interna | Separador entre itens. |

### `select-menu` — 3 raízes (+1 interna)
| Export | Classe | Racional |
|---|---|---|
| `MenuTrigger` | raiz | Botão que abre o menu. |
| `ListboxOption` | raiz | Opção da lista (active). |
| `SelectMenu` | raiz | Trigger + listbox (+ busca). |
| `MenuAnchor` | interna | Ancora de posicionamento. |

### `modal` — 4 raízes (+1 interna)
| Export | Classe | Racional |
|---|---|---|
| `Dialog` | raiz | Superfície do diálogo (sm/md/lg). |
| `Modal` | raiz | Diálogo + backdrop + foco. |
| `ConfirmDialog` | raiz | Confirmação simples (árvore própria, size sm). |
| `TypedConfirmDialog` | raiz | Confirmação com input de texto exato (árvore própria, size sm). |
| `Backdrop` | interna | Fundo escurecido. |

### `notice` — 1 raiz
| Export | Classe | Racional |
|---|---|---|
| `Notice` | raiz | Aviso inline (tone/dashed). |

### `toast` — 1 raiz (+1 interna)
| Export | Classe | Racional |
|---|---|---|
| `Toast` | raiz | Aviso flutuante com ação e fechar. |
| `ToastProvider` | interna | Contexto; não é desenhável. |

### `table` — 2 raízes (+4 internas)
| Export | Classe | Racional |
|---|---|---|
| `Table` | raiz | Tabela composta (cabeçalho + linhas). |
| `PaginationBar` | raiz | Barra de paginação. |
| `TableContainer` | interna | Wrapper de scroll. |
| `Th` | interna | Célula de cabeçalho. |
| `Td` | interna | Célula de dados. |
| `SortableTh` | interna | Cabeçalho ordenável. |

### `tooltip` — 1 raiz
| Export | Classe | Racional |
|---|---|---|
| `Tooltip` | raiz | Balão flutuante. |

### `badge` — 2 raízes
| Export | Classe | Racional |
|---|---|---|
| `Badge` | raiz | Pílula (tone/variant/size/mono/dot). |
| `StatusDotBadge` | raiz | Selo de telemetria com ponto. |
