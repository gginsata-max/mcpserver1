"""SQLite V3 schema, indexes, and FTS5 virtual tables for memory_bank.db."""

from __future__ import annotations

import sqlite3

CURRENT_SCHEMA_VERSION = 3

SCHEMA_STATEMENTS = [
    """
    CREATE TABLE IF NOT EXISTS meta (
        key TEXT PRIMARY KEY,
        value TEXT NOT NULL,
        updated_at TEXT NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS files (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        path TEXT UNIQUE NOT NULL,
        lang TEXT NOT NULL,
        sha256 TEXT NOT NULL,
        mtime REAL NOT NULL,
        line_count INTEGER NOT NULL DEFAULT 0,
        component_key TEXT NOT NULL DEFAULT '',
        purpose TEXT NOT NULL DEFAULT '',
        updated_at TEXT NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS symbols (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        file_path TEXT NOT NULL,
        name TEXT NOT NULL,
        qualname TEXT NOT NULL,
        kind TEXT NOT NULL,
        signature TEXT NOT NULL DEFAULT '',
        docstring TEXT NOT NULL DEFAULT '',
        lineno INTEGER NOT NULL DEFAULT 0,
        end_lineno INTEGER NOT NULL DEFAULT 0
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS calls (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        caller_file TEXT NOT NULL,
        caller_symbol TEXT NOT NULL,
        callee_name TEXT NOT NULL,
        lineno INTEGER NOT NULL DEFAULT 0
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS dependencies (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        file_path TEXT NOT NULL,
        target_module TEXT NOT NULL,
        imported_symbols TEXT NOT NULL DEFAULT '',
        lineno INTEGER NOT NULL DEFAULT 0
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS db_models (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        file_path TEXT NOT NULL,
        class_name TEXT NOT NULL,
        table_name TEXT NOT NULL,
        columns_json TEXT NOT NULL DEFAULT '[]',
        foreign_keys_json TEXT NOT NULL DEFAULT '[]',
        relationships_json TEXT NOT NULL DEFAULT '[]',
        docstring TEXT NOT NULL DEFAULT '',
        lineno INTEGER NOT NULL DEFAULT 0
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS api_endpoints (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        file_path TEXT NOT NULL,
        http_method TEXT NOT NULL,
        route_path TEXT NOT NULL,
        normalized_path TEXT NOT NULL,
        handler_name TEXT NOT NULL,
        service_name TEXT NOT NULL DEFAULT '',
        docstring TEXT NOT NULL DEFAULT '',
        lineno INTEGER NOT NULL DEFAULT 0
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS api_clients (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        file_path TEXT NOT NULL,
        caller_symbol TEXT NOT NULL DEFAULT '',
        client_kind TEXT NOT NULL,
        http_method TEXT NOT NULL DEFAULT 'ANY',
        target_service TEXT NOT NULL DEFAULT '',
        raw_target TEXT NOT NULL,
        normalized_path TEXT NOT NULL,
        lineno INTEGER NOT NULL DEFAULT 0
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS events (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        file_path TEXT NOT NULL,
        symbol TEXT NOT NULL DEFAULT '',
        direction TEXT NOT NULL,
        topic_const TEXT NOT NULL DEFAULT '',
        topic_name TEXT NOT NULL,
        lineno INTEGER NOT NULL DEFAULT 0
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS test_links (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        test_file TEXT NOT NULL,
        target_file TEXT NOT NULL,
        link_reason TEXT NOT NULL DEFAULT ''
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS config_refs (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        file_path TEXT NOT NULL,
        key_name TEXT NOT NULL,
        kind TEXT NOT NULL,
        default_value TEXT NOT NULL DEFAULT '',
        is_secret INTEGER NOT NULL DEFAULT 0,
        symbol TEXT NOT NULL DEFAULT '',
        lineno INTEGER NOT NULL DEFAULT 0
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS components (
        key TEXT PRIMARY KEY,
        name TEXT NOT NULL,
        category TEXT NOT NULL,
        layer TEXT NOT NULL,
        description TEXT NOT NULL DEFAULT '',
        files_json TEXT NOT NULL DEFAULT '[]',
        models_json TEXT NOT NULL DEFAULT '[]',
        endpoints_json TEXT NOT NULL DEFAULT '[]',
        dependencies_json TEXT NOT NULL DEFAULT '[]',
        dep_edges_json TEXT NOT NULL DEFAULT '[]',
        updated_at TEXT NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS roadmap_items (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        group_name TEXT UNIQUE NOT NULL,
        status TEXT NOT NULL DEFAULT 'Beklemede',
        verification TEXT NOT NULL DEFAULT '',
        notes TEXT NOT NULL DEFAULT '',
        updated_at TEXT NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS decisions (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        title TEXT NOT NULL,
        decision TEXT NOT NULL,
        rationale TEXT NOT NULL DEFAULT '',
        created_at TEXT NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS errors (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        title TEXT NOT NULL,
        symptom TEXT NOT NULL,
        root_cause TEXT NOT NULL DEFAULT '',
        solution TEXT NOT NULL DEFAULT '',
        created_at TEXT NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS memory_file_links (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        entity_type TEXT NOT NULL,
        entity_id INTEGER NOT NULL,
        file_path TEXT NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS feature_flags (
        name TEXT PRIMARY KEY,
        description TEXT NOT NULL DEFAULT '',
        status TEXT NOT NULL DEFAULT 'Kapalı',
        enabled_for TEXT NOT NULL DEFAULT '',
        condition TEXT NOT NULL DEFAULT '',
        updated_at TEXT NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS approved_libraries (
        name TEXT PRIMARY KEY,
        version TEXT NOT NULL DEFAULT '',
        reason TEXT NOT NULL DEFAULT '',
        approved_at TEXT NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS tasks (
        id TEXT PRIMARY KEY,
        project TEXT NOT NULL,
        title TEXT NOT NULL,
        description TEXT NOT NULL DEFAULT '',
        status TEXT NOT NULL DEFAULT 'proposed',
        requires_approval INTEGER NOT NULL DEFAULT 1,
        analysis_done INTEGER NOT NULL DEFAULT 0,
        progress INTEGER NOT NULL DEFAULT 0,
        depends_on TEXT NOT NULL DEFAULT '',
        created_by TEXT NOT NULL DEFAULT 'planner',
        updated_by TEXT NOT NULL DEFAULT '',
        notes TEXT NOT NULL DEFAULT '',
        created_at TEXT NOT NULL,
        updated_at TEXT NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS file_locks (
        file_path TEXT PRIMARY KEY,
        locked_by_agent_id TEXT NOT NULL,
        lock_type TEXT NOT NULL DEFAULT 'write',
        acquired_at TEXT NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS blackboard (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        agent_id TEXT NOT NULL,
        topic TEXT NOT NULL,
        payload_json TEXT NOT NULL,
        created_at TEXT NOT NULL
    )
    """,
    "CREATE INDEX IF NOT EXISTS idx_symbols_file ON symbols(file_path)",
    "CREATE INDEX IF NOT EXISTS idx_symbols_name ON symbols(name)",
    "CREATE INDEX IF NOT EXISTS idx_calls_file ON calls(caller_file)",
    "CREATE INDEX IF NOT EXISTS idx_calls_callee ON calls(callee_name)",
    "CREATE INDEX IF NOT EXISTS idx_deps_file ON dependencies(file_path)",
    "CREATE INDEX IF NOT EXISTS idx_endpoints_norm ON api_endpoints(normalized_path)",
    "CREATE INDEX IF NOT EXISTS idx_endpoints_file ON api_endpoints(file_path)",
    "CREATE INDEX IF NOT EXISTS idx_clients_norm ON api_clients(normalized_path)",
    "CREATE INDEX IF NOT EXISTS idx_clients_file ON api_clients(file_path)",
    "CREATE INDEX IF NOT EXISTS idx_events_topic ON events(topic_name)",
    "CREATE INDEX IF NOT EXISTS idx_events_file ON events(file_path)",
    "CREATE INDEX IF NOT EXISTS idx_test_links_target ON test_links(target_file)",
    "CREATE INDEX IF NOT EXISTS idx_config_refs_key ON config_refs(key_name)",
    "CREATE INDEX IF NOT EXISTS idx_config_refs_file ON config_refs(file_path)",
    "CREATE INDEX IF NOT EXISTS idx_memory_links_file ON memory_file_links(file_path)",
    "CREATE INDEX IF NOT EXISTS idx_tasks_project_status ON tasks(project, status)",
    "CREATE VIRTUAL TABLE IF NOT EXISTS fts_code USING fts5(entity_type, file_path, title, body)",
    "CREATE VIRTUAL TABLE IF NOT EXISTS fts_memory USING fts5(entity_type, entity_id UNINDEXED, title, body, files)",
]


def ensure_schema(conn: sqlite3.Connection) -> None:
    """Create or migrate V3 schema tables, indexes, and FTS5 tables."""
    cur = conn.cursor()
    for stmt in SCHEMA_STATEMENTS:
        cur.execute(stmt)
    cur.execute(
        """
        INSERT INTO meta (key, value, updated_at)
        VALUES ('schema_version', ?, datetime('now'))
        ON CONFLICT(key) DO UPDATE SET value = excluded.value, updated_at = excluded.updated_at
        """,
        (str(CURRENT_SCHEMA_VERSION),),
    )
    conn.commit()
