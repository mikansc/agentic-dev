---
trigger: always_on
description: Always use RTK CLI proxy (rtk <cmd>) for repository commands and queries to save tokens.
---

# RTK (Rust Token Killer) Execution Rule

Always use `rtk` when running shell commands and queries in this repository.

## Command Guidelines:
- **Git**: `rtk git ...` (e.g., `rtk git status`, `rtk git diff`, `rtk git log`, `rtk git branch`)
- **Search & Grep**: `rtk rg ...`, `rtk grep ...`, `rtk ast-grep ...`
- **File & Directory Inspection**: `rtk ls ...`, `rtk tree ...`, `rtk find ...`, `rtk read ...`
- **Tests & Linters**: `rtk test ...`, `rtk pytest ...`, `rtk vitest ...`, `rtk jest ...`, `rtk lint ...`, `rtk tsc ...`
- **Package Managers**: `rtk pnpm ...`, `rtk npm ...`, `rtk bun ...`, `rtk cargo ...`
- **Containers**: `rtk docker ...`, `rtk kubectl ...`
- **Fallback**: Only use `rtk bypass <cmd>` when raw, uncompressed output is strictly necessary.
