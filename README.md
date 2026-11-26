# Antigravity Control Center & Code Memory V3

A modular, project-independent **Model Context Protocol (MCP)** server and interactive architecture dashboard powered by a single per-project SQLite database (`memory_bank.db`).

[![License: MIT](https://img.shields.io/badge/License-MIT-white.svg)](LICENSE)

## Architecture Overview

- **Single-File Project Memory (`<project_root>/memory_bank.db`)**: Keeps your repository clean—no scattered `memory-bank/` or markdown folders are created automatically. Uses SQLite **WAL** mode, `busy_timeout=5000`, `foreign_keys=ON`, schema versioning, and **FTS5** full-text search.
- **6-Layer Incremental Indexer (`src/indexer/`)**:
  1. **Deep Recursive Python AST**: Indexes factory functions (`create_app()`), `APIRouter`/`Blueprint` prefixes, SQLAlchemy models (`Mapped[...]` & `Column(...)`) + foreign keys, and call graphs.
  2. **API ↔ Client & Microservice Bridge**: Links backend routes with Python HTTP clients (`httpx`/`requests`/call matrices) and frontend `fetch()`/`WebSocket`/`<form>` calls.
  3. **EventBus Pub/Sub**: Resolves `TOPIC_*`/`EVENT_*` constants and matches AMQP-style wildcards (`#`, `*`).
  4. **Test ↔ Code Mapping**: Links `test_*.py` / `*.spec.js` suites to target source modules and endpoints.
  5. **Config & Feature Flags**: Indexes `.env*` (secrets masked), `os.getenv`, Pydantic `BaseSettings`, and Python/JS/HTML feature flags.
  6. **Incremental & `.gitignore`-Aware**: Updates only changed files via `(mtime, sha256)` and excludes ignored/vendor directories automatically.
- **Standalone Dark Web Dashboard (`:8321`)**: Interactive SVG dependency graph, blast-radius impact analysis, file brief inspector, human-in-the-loop task approval, and live telemetry.

---

## 14 High-Signal MCP Tools (+ Prompts & Resource)

| Tool | Type | Purpose |
| :--- | :--- | :--- |
| `project_status` | Read | Stage, last done, next step, and indexed counts (or workspace overview when no project is selected). |
| `select_project` | Write (Session) | Select or clear the active session project so other tools can omit `project_path`. |
| `read_file` | Read | Safely read line-numbered slices of project files (blocks path traversal and `.env`/key/secret files). |
| `project_sync` | Write | Incremental 6-layer codebase sync + non-destructive legacy `memory-bank/` import. |
| `file_brief` | Read | Single-call file briefing: symbols, routes, callers, events, flags, tests, decisions, errors, locks. |
| `impact_analysis` | Read | Blast-radius analysis for a file, symbol, route, event topic, or feature flag + target `pytest` command. |
| `code_search` | Read | Fast FTS5 search across indexed code and memory records (`scope: all \| code \| memory`). |
| `architecture_map` | Read | Modular views (`components`, `models`, `routes`, `clients`, `events`, `flags`, `tests`, `files`). |
| `memory_record` | Write | Record decisions, resolved errors, progress, feature flags, or approved libraries with file links. |
| `memory_query` | Read | Query decisions, errors, roadmap, feature flags, and libraries. |
| `task_manage` | R/W | Create (single/batch JSON), list, update, approve (evidence-gated for agents), reject, or summarize tasks. |
| `coord_manage` | R/W | Atomic SQLite file locks (`BEGIN IMMEDIATE`) and shared multi-agent blackboard. |
| `export_markdown` | Read/Write | Export a clean Markdown report from `memory_bank.db`. |
| `agent_assets` | Read | List and inspect bundled `skills/`, `agents/`, and `rules/`. |

- **Built-in MCP Prompts:** `session_start`, `architecture_review`, `impact_check`
- **Built-in MCP Resource:** `memory://projects`

---

## Quick Start

### 1. Desktop & CLI MCP Clients (Claude Desktop, Gemini, Claude Code, Cursor)

**Claude Desktop (via Docker HTTP `/mcp` + `mcp-remote`):**
```json
{
  "mcpServers": {
    "memory-bank": {
      "command": "npx",
      "args": ["-y", "mcp-remote", "http://127.0.0.1:8321/mcp", "--allow-http"]
    }
  }
}
```

**Claude Desktop / Cursor / Gemini (direct local `stdio` via `mcp-stdio.sh`):**
```json
{
  "mcpServers": {
    "memory-bank": {
      "command": "/path/to/mcpserver1/mcp-stdio.sh",
      "args": ["/path/to/your/workspace"]
    }
  }
}
```

**Claude Code CLI:**
```bash
claude mcp add --transport http memory-bank http://127.0.0.1:8321/mcp
```

### 2. Standalone Web Dashboard (Docker)

**Option A — Helper script (recommended, runs non-root as your host UID/GID):**
```bash
./start.sh /path/to/your/workspace
# Dashboard: http://127.0.0.1:8321
```

**Option B — Docker Compose:**
```bash
cp .env.example .env
# Edit WORKSPACE_DIR and HOST_WORKSPACE_ROOT in .env
PUID=$(id -u) PGID=$(id -g) docker compose up -d --build
```

Manage the container anytime with `./status.sh` and `./stop.sh`.

---

## Security Model

- **Loopback by default**: Binds to `127.0.0.1:8321` unless `DASHBOARD_HOST=0.0.0.0` is explicitly set.
- **Token protection**: Remote access requires `DASHBOARD_TOKEN` (`Authorization: Bearer <token>` or `X-Dashboard-Token`).
- **Workspace containment & secret blocking**: `/api/file` strictly enforces `WORKSPACE_ROOT` boundaries and blocks `.env*`, `.pem`, `.key`, and `*secret*` / `*credential*` files.
- **XSS-safe & evidence-gated approvals**: All dynamic dashboard content is HTML-escaped / rendered via `textContent`, and MCP agents cannot approve tasks without `verification_evidence`.

---

## Running Tests

```bash
PYTHONPATH=. pytest -v tests
```

Optional external repo benchmark:
```bash
BENCHMARK_PROJECT_DIR=/path/to/large/project PYTHONPATH=. pytest -v tests
```

## Contributing & License

Open-source under the [MIT License](LICENSE). Forks, issues, and pull requests are welcome!
