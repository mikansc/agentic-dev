# Data Model: Ajustes nos elementos da Navbar

**Feature**: `017-navbar-center-alignment` | **Date**: 2026-10-27

Esta feature é só visual, no frontend. Ela não cria nem altera entidades, schemas, tabelas, migrações,
eventos de WebSocket ou endpoints REST.

Dados já existentes que a navbar lê (sem mudança):

| Origem | Campo | Uso na navbar |
|---|---|---|
| `useAppSettings()` | `instance_name` | Nome da marca (agora truncado com reticências quando longo) |
| `useSelectedProject()` | `project.name` | Rótulo do seletor (180px, truncado, `title` com o nome completo) |
| `ShellContext` `ProjectStatus` | `connected` | Texto e cor do `Pill` de conexão |
| query `project(id)` | `runner_online` | Status do runner |

## Constantes de layout (novas, só no frontend)

| Nome | Valor | Significado |
|---|---|---|
| `PROJECT_SWITCHER_WIDTH` | `180px` | Largura fixa do seletor de projeto (FR-005) |
| `NAVBAR_COMPACT_MAX` | `900px` | Até esta largura, os rótulos da navbar são ocultados (research R3) |
| `NAVBAR_NARROW_MAX` | `520px` | Até esta largura, vale o layout de recurso para telas estreitas (research R4) |
