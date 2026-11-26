# Antigravity & AI Agent V3 Setup Instructions

## 1. Architecture
- **MCP Server (stdio):** `python -m src.server` exposes 12 high-signal tools backed by `<project_root>/memory_bank.db`.
- **Web Dashboard (`:8321`):** Standalone UI (`python -m src.server --web` or `./start.sh /path/to/workspace`) reading the same `memory_bank.db` files in WAL mode.

## 2. 12 MCP Tools
- `project_status`, `project_sync`
- `file_brief`, `impact_analysis`, `code_search`, `architecture_map`
- `memory_record`, `memory_query`, `export_markdown`
- `task_manage`, `coord_manage`, `agent_assets`
