"""Incremental 6-layer codebase indexer engine."""

from __future__ import annotations

import datetime
import hashlib
import os
import sqlite3
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from src.db.connection import open_db
from src.indexer.ignore import IgnoreMatcher
from src.indexer.js_html import parse_frontend_file
from src.indexer.linker import resolve_and_link
from src.indexer.python_ast import SECRET_KEY_WORDS, parse_python_file
from src.memory.legacy_import import import_legacy_memory_bank

EXT_LANG = {
    ".py": "python",
    ".js": "javascript",
    ".mjs": "javascript",
    ".ts": "typescript",
    ".html": "html",
}


def _file_sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def _collect_source_files(project_root: Path) -> Tuple[List[Tuple[str, Path, str]], List[Path]]:
    matcher = IgnoreMatcher.for_root(project_root)
    source_files: List[Tuple[str, Path, str]] = []
    env_files: List[Path] = []

    for dirpath, dirnames, filenames in os.walk(project_root):
        cur_dir = Path(dirpath)
        rel_dir = "" if cur_dir == project_root else cur_dir.relative_to(project_root).as_posix()

        # Prune ignored directories in-place
        kept_dirs = []
        for d in sorted(dirnames):
            d_rel = f"{rel_dir}/{d}" if rel_dir else d
            if not matcher.is_ignored(d_rel, is_dir=True):
                kept_dirs.append(d)
        dirnames[:] = kept_dirs

        for fname in sorted(filenames):
            fpath = cur_dir / fname
            rel_file = f"{rel_dir}/{fname}" if rel_dir else fname
            if fname.startswith(".env") and cur_dir == project_root:
                env_files.append(fpath)
                continue
            if matcher.is_ignored(rel_file, is_dir=False):
                continue
            lang = EXT_LANG.get(fpath.suffix.lower())
            if lang:
                source_files.append((rel_file, fpath, lang))

    return source_files, env_files


def _clear_file_records(cur: sqlite3.Cursor, rel_path: str) -> None:
    for tbl, col in (
        ("symbols", "file_path"),
        ("calls", "caller_file"),
        ("dependencies", "file_path"),
        ("db_models", "file_path"),
        ("api_endpoints", "file_path"),
        ("api_clients", "file_path"),
        ("events", "file_path"),
        ("config_refs", "file_path"),
    ):
        cur.execute(f"DELETE FROM {tbl} WHERE {col} = ?", (rel_path,))


def _insert_parsed(cur: sqlite3.Cursor, parsed: Dict[str, Any]) -> None:
    import json

    for s in parsed["symbols"]:
        cur.execute(
            """INSERT INTO symbols (file_path, name, qualname, kind, signature, docstring, lineno, end_lineno)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
            (s["file_path"], s["name"], s["qualname"], s["kind"], s["signature"], s["docstring"], s["lineno"], s["end_lineno"]),
        )
    for c in parsed["calls"]:
        cur.execute(
            "INSERT INTO calls (caller_file, caller_symbol, callee_name, lineno) VALUES (?, ?, ?, ?)",
            (c["caller_file"], c["caller_symbol"], c["callee_name"], c["lineno"]),
        )
    for d in parsed["dependencies"]:
        cur.execute(
            "INSERT INTO dependencies (file_path, target_module, imported_symbols, lineno) VALUES (?, ?, ?, ?)",
            (d["file_path"], d["target_module"], d["imported_symbols"], d["lineno"]),
        )
    for m in parsed["db_models"]:
        cur.execute(
            """INSERT INTO db_models (file_path, class_name, table_name, columns_json, foreign_keys_json, relationships_json, docstring, lineno)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                m["file_path"],
                m["class_name"],
                m["table_name"],
                json.dumps(m["columns"]),
                json.dumps(m["foreign_keys"]),
                json.dumps(m["relationships"]),
                m["docstring"],
                m["lineno"],
            ),
        )
    for ep in parsed["api_endpoints"]:
        cur.execute(
            """INSERT INTO api_endpoints (file_path, http_method, route_path, normalized_path, handler_name, service_name, docstring, lineno)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                ep["file_path"],
                ep["http_method"],
                ep["route_path"],
                ep["normalized_path"],
                ep["handler_name"],
                ep["service_name"],
                ep["docstring"],
                ep["lineno"],
            ),
        )
    for cl in parsed["api_clients"]:
        cur.execute(
            """INSERT INTO api_clients (file_path, caller_symbol, client_kind, http_method, target_service, raw_target, normalized_path, lineno)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                cl["file_path"],
                cl["caller_symbol"],
                cl["client_kind"],
                cl["http_method"],
                cl["target_service"],
                cl["raw_target"],
                cl["normalized_path"],
                cl["lineno"],
            ),
        )
    for ev in parsed["events"]:
        cur.execute(
            """INSERT INTO events (file_path, symbol, direction, topic_const, topic_name, lineno)
               VALUES (?, ?, ?, ?, ?, ?)""",
            (ev["file_path"], ev["symbol"], ev["direction"], ev["topic_const"], ev["topic_name"], ev["lineno"]),
        )
    for cfg in parsed["config_refs"]:
        cur.execute(
            """INSERT INTO config_refs (file_path, key_name, kind, default_value, is_secret, symbol, lineno)
               VALUES (?, ?, ?, ?, ?, ?, ?)""",
            (cfg["file_path"], cfg["key_name"], cfg["kind"], cfg["default_value"], cfg["is_secret"], cfg["symbol"], cfg["lineno"]),
        )


def _index_env_files(cur: sqlite3.Cursor, project_root: Path, env_files: List[Path]) -> None:
    cur.execute("DELETE FROM config_refs WHERE kind = 'env_file'")
    for env_path in env_files:
        try:
            rel = env_path.relative_to(project_root).as_posix()
            lines = env_path.read_text(encoding="utf-8", errors="ignore").splitlines()
        except OSError:
            continue
        for idx, raw in enumerate(lines, start=1):
            s = raw.strip()
            if not s or s.startswith("#") or "=" not in s:
                continue
            k, v = s.split("=", 1)
            k, v = k.strip(), v.strip()
            is_sec = 1 if any(w in k.lower() for w in SECRET_KEY_WORDS) else 0
            cur.execute(
                """INSERT INTO config_refs (file_path, key_name, kind, default_value, is_secret, symbol, lineno)
                   VALUES (?, ?, 'env_file', ?, ?, '', ?)""",
                (rel, k, "********" if (is_sec and v) else v[:120], is_sec, idx),
            )


def _rebuild_fts_code(cur: sqlite3.Cursor) -> None:
    cur.execute("DELETE FROM fts_code")
    for r in cur.execute("SELECT path, purpose, component_key FROM files").fetchall():
        cur.execute(
            "INSERT INTO fts_code (entity_type, file_path, title, body) VALUES ('file', ?, ?, ?)",
            (r["path"], r["path"], f"{r['component_key']} {r['purpose']}"),
        )
    for r in cur.execute("SELECT file_path, name, kind, signature, docstring FROM symbols").fetchall():
        cur.execute(
            "INSERT INTO fts_code (entity_type, file_path, title, body) VALUES ('symbol', ?, ?, ?)",
            (r["file_path"], r["name"], f"{r['kind']} {r['signature']} {r['docstring']}"),
        )
    for r in cur.execute("SELECT file_path, http_method, route_path, handler_name FROM api_endpoints").fetchall():
        cur.execute(
            "INSERT INTO fts_code (entity_type, file_path, title, body) VALUES ('endpoint', ?, ?, ?)",
            (r["file_path"], f"{r['http_method']} {r['route_path']}", r["handler_name"]),
        )
    for r in cur.execute("SELECT file_path, class_name, table_name, docstring FROM db_models").fetchall():
        cur.execute(
            "INSERT INTO fts_code (entity_type, file_path, title, body) VALUES ('model', ?, ?, ?)",
            (r["file_path"], f"{r['class_name']} {r['table_name']}", r["docstring"]),
        )
    for r in cur.execute("SELECT file_path, topic_name, topic_const, direction FROM events").fetchall():
        cur.execute(
            "INSERT INTO fts_code (entity_type, file_path, title, body) VALUES ('event', ?, ?, ?)",
            (r["file_path"], r["topic_name"], f"{r['direction']} {r['topic_const']}"),
        )


def sync_project(
    project_root: Path,
    full: bool = False,
    import_legacy: bool = True,
    db_override: Optional[Path] = None,
) -> Dict[str, Any]:
    """Incrementally scan codebase, link components/events/tests, and optionally import legacy MB."""
    t0 = time.monotonic()
    root = project_root.resolve()
    legacy_res: Dict[str, Any] = {"imported": False}
    if import_legacy:
        legacy_res = import_legacy_memory_bank(root, force=False, db_override=db_override)

    source_files, env_files = _collect_source_files(root)
    now = datetime.datetime.now(datetime.timezone.utc).replace(microsecond=0).isoformat()
    updated_count = 0
    skipped_count = 0
    removed_count = 0

    with open_db(root, db_override=db_override) as conn:
        cur = conn.cursor()
        existing = {r["path"]: (r["mtime"], r["sha256"]) for r in cur.execute("SELECT path, mtime, sha256 FROM files").fetchall()}
        disk_paths = {rel for rel, _, _ in source_files}

        # Prune deleted or newly-ignored files
        for old_path in set(existing) - disk_paths:
            _clear_file_records(cur, old_path)
            cur.execute("DELETE FROM files WHERE path = ?", (old_path,))
            removed_count += 1

        for rel_path, fpath, lang in source_files:
            try:
                stat = fpath.stat()
            except OSError:
                continue
            prev = existing.get(rel_path)
            if not full and prev and abs(prev[0] - stat.st_mtime) < 1e-6:
                skipped_count += 1
                continue

            try:
                sha = _file_sha256(fpath)
            except OSError:
                continue
            if not full and prev and prev[1] == sha:
                cur.execute("UPDATE files SET mtime = ? WHERE path = ?", (stat.st_mtime, rel_path))
                skipped_count += 1
                continue

            try:
                text = fpath.read_text(encoding="utf-8", errors="ignore")
            except OSError:
                continue

            _clear_file_records(cur, rel_path)
            if lang == "python":
                try:
                    parsed = parse_python_file(rel_path, text)
                except SyntaxError:
                    parsed = {
                        "purpose": "",
                        "symbols": [],
                        "calls": [],
                        "dependencies": [],
                        "db_models": [],
                        "api_endpoints": [],
                        "api_clients": [],
                        "events": [],
                        "config_refs": [],
                    }
            else:
                parsed = parse_frontend_file(rel_path, text, lang)

            _insert_parsed(cur, parsed)
            line_count = len(text.splitlines())
            cur.execute(
                """
                INSERT INTO files (path, lang, sha256, mtime, line_count, component_key, purpose, updated_at)
                VALUES (?, ?, ?, ?, ?, '', ?, ?)
                ON CONFLICT(path) DO UPDATE SET
                    lang = excluded.lang,
                    sha256 = excluded.sha256,
                    mtime = excluded.mtime,
                    line_count = excluded.line_count,
                    purpose = excluded.purpose,
                    updated_at = excluded.updated_at
                """,
                (rel_path, lang, sha, stat.st_mtime, line_count, parsed.get("purpose", ""), now),
            )
            updated_count += 1

        _index_env_files(cur, root, env_files)
        if updated_count > 0 or removed_count > 0 or full:
            link_stats = resolve_and_link(conn)
            _rebuild_fts_code(cur)
        else:
            link_stats = {
                "components": cur.execute("SELECT COUNT(*) FROM components").fetchone()[0],
                "test_links": cur.execute("SELECT COUNT(*) FROM test_links").fetchone()[0],
            }

        cur.execute(
            """
            INSERT INTO meta (key, value, updated_at) VALUES ('last_indexed_at', ?, ?)
            ON CONFLICT(key) DO UPDATE SET value = excluded.value, updated_at = excluded.updated_at
            """,
            (now, now),
        )

        counts = {
            "files": cur.execute("SELECT COUNT(*) FROM files").fetchone()[0],
            "symbols": cur.execute("SELECT COUNT(*) FROM symbols").fetchone()[0],
            "db_models": cur.execute("SELECT COUNT(*) FROM db_models").fetchone()[0],
            "api_endpoints": cur.execute("SELECT COUNT(*) FROM api_endpoints").fetchone()[0],
            "api_clients": cur.execute("SELECT COUNT(*) FROM api_clients").fetchone()[0],
            "events": cur.execute("SELECT COUNT(*) FROM events").fetchone()[0],
            "config_refs": cur.execute("SELECT COUNT(*) FROM config_refs").fetchone()[0],
            "test_links": link_stats["test_links"],
            "components": link_stats["components"],
        }

    elapsed_ms = round((time.monotonic() - t0) * 1000, 1)
    return {
        "project": root.name,
        "updated_files": updated_count,
        "skipped_files": skipped_count,
        "removed_files": removed_count,
        "duration_ms": elapsed_ms,
        "legacy_import": legacy_res,
        "counts": counts,
    }
