"""Read-only FTS5 search, file brief, blast-radius impact analysis, and architecture graph."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any, Dict, List, Optional

from src.db.connection import db_exists, open_db
from src.indexer.linker import topic_matches
from src.indexer.python_ast import normalize_route_path


def _fts_query_expr(raw: str) -> str:
    tokens = re.findall(r"[A-Za-z0-9_]+", raw or "")
    if not tokens:
        return ""
    return " ".join(f'"{t}"*' for t in tokens[:8])


def get_file_brief(
    project_root: Path,
    file_path: str,
    db_override: Optional[Path] = None,
) -> Dict[str, Any]:
    """Return a single-call briefing for any file: symbols, routes, callers, events, flags, tests, decisions, errors."""
    if not db_exists(project_root, db_override):
        return {"found": False, "error": "memory_bank.db not found. Run project_sync first."}

    target = file_path.strip().lstrip("./")
    with open_db(project_root, readonly=True, db_override=db_override) as conn:
        frow = conn.execute("SELECT * FROM files WHERE path = ?", (target,)).fetchone()
        if not frow:
            frow = conn.execute("SELECT * FROM files WHERE path LIKE ? LIMIT 1", (f"%{target}%",)).fetchone()
        if not frow:
            return {"found": False, "file_path": target, "error": f"File '{target}' is not in index."}

        fpath = frow["path"]
        symbols = [dict(r) for r in conn.execute("SELECT name, kind, signature, lineno FROM symbols WHERE file_path = ? ORDER BY lineno", (fpath,)).fetchall()]
        endpoints = [dict(r) for r in conn.execute("SELECT http_method, route_path, normalized_path, handler_name, lineno FROM api_endpoints WHERE file_path = ? ORDER BY lineno", (fpath,)).fetchall()]
        outgoing_clients = [dict(r) for r in conn.execute("SELECT client_kind, http_method, raw_target, normalized_path, target_service, lineno FROM api_clients WHERE file_path = ? ORDER BY lineno", (fpath,)).fetchall()]
        events = [dict(r) for r in conn.execute("SELECT direction, topic_name, topic_const, symbol, lineno FROM events WHERE file_path = ? ORDER BY lineno", (fpath,)).fetchall()]
        configs = [dict(r) for r in conn.execute("SELECT key_name, kind, default_value, is_secret, lineno FROM config_refs WHERE file_path = ? ORDER BY lineno", (fpath,)).fetchall()]
        tests = [dict(r) for r in conn.execute("SELECT test_file, link_reason FROM test_links WHERE target_file = ?", (fpath,)).fetchall()]
        locks = [dict(r) for r in conn.execute("SELECT locked_by_agent_id, lock_type, acquired_at FROM file_locks WHERE file_path = ?", (fpath,)).fetchall()]

        # Who calls routes exposed by this file?
        incoming_callers: List[Dict[str, Any]] = []
        for ep in endpoints:
            rows = conn.execute(
                "SELECT file_path, client_kind, http_method, raw_target, lineno FROM api_clients WHERE normalized_path = ?",
                (ep["normalized_path"],),
            ).fetchall()
            for r in rows:
                incoming_callers.append(dict(r))

        # Who imports this module? (exact module/package match, no bare stem wildcard)
        importers: List[Dict[str, Any]] = []
        if fpath.endswith(".py"):
            mod_stem = fpath.replace("/", ".").removesuffix(".py").removesuffix(".__init__")
            file_stem = Path(fpath).stem
            parent_mod = mod_stem.rsplit(".", 1)[0] if "." in mod_stem else ""
            parent_dir = Path(fpath).parent.as_posix()
            seen_imp: set[tuple[str, int]] = set()
            for r in conn.execute("SELECT file_path, target_module, imported_symbols, lineno FROM dependencies").fetchall():
                rf = r["file_path"]
                if rf == fpath:
                    continue
                tmod = r["target_module"] or ""
                isyms = {s.strip().split(" as ")[0].strip() for s in (r["imported_symbols"] or "").split(",") if s.strip()}
                matched = False
                if tmod == mod_stem or tmod.startswith(mod_stem + "."):
                    matched = True
                elif file_stem != "__init__" and parent_mod and tmod == parent_mod and file_stem in isyms:
                    matched = True
                elif file_stem != "__init__" and Path(rf).parent.as_posix() == parent_dir:
                    if tmod == f".{file_stem}" or (tmod == "." and file_stem in isyms):
                        matched = True
                if matched and (rf, r["lineno"]) not in seen_imp:
                    seen_imp.add((rf, r["lineno"]))
                    importers.append({"file_path": rf, "lineno": r["lineno"]})

        decisions = [
            dict(r)
            for r in conn.execute(
                """
                SELECT d.id, d.title, d.decision, d.created_at FROM decisions d
                JOIN memory_file_links l ON l.entity_type = 'decision' AND l.entity_id = d.id
                WHERE l.file_path = ? OR ? LIKE '%' || l.file_path || '%'
                ORDER BY d.id DESC LIMIT 10
                """,
                (fpath, fpath),
            ).fetchall()
        ]
        errors = [
            dict(r)
            for r in conn.execute(
                """
                SELECT e.id, e.title, e.symptom, e.solution, e.created_at FROM errors e
                JOIN memory_file_links l ON l.entity_type = 'error' AND l.entity_id = e.id
                WHERE l.file_path = ? OR ? LIKE '%' || l.file_path || '%'
                ORDER BY e.id DESC LIMIT 10
                """,
                (fpath, fpath),
            ).fetchall()
        ]

    return {
        "found": True,
        "file": dict(frow),
        "symbols": symbols,
        "endpoints": endpoints,
        "incoming_route_callers": incoming_callers,
        "outgoing_clients": outgoing_clients,
        "importers": importers,
        "events": events,
        "config_and_flags": configs,
        "linked_tests": tests,
        "active_locks": locks,
        "decisions": decisions,
        "errors": errors,
    }


def run_impact_analysis(
    project_root: Path,
    target: str,
    target_type: str = "auto",
    db_override: Optional[Path] = None,
) -> Dict[str, Any]:
    """Compute blast radius for a file, symbol, API route, event topic, or feature flag."""
    if not db_exists(project_root, db_override):
        return {"found": False, "error": "memory_bank.db not found. Run project_sync first."}

    clean = (target or "").strip()
    kind = (target_type or "auto").strip().lower()
    if kind == "auto":
        if clean.startswith("/") or clean.startswith(("GET ", "POST ", "PUT ", "DELETE ", "PATCH ")):
            kind = "route"
        elif "." in clean and not clean.endswith((".py", ".js", ".ts", ".html")):
            kind = "topic"
        elif clean.endswith((".py", ".js", ".ts", ".html")) or "/" in clean:
            kind = "file"
        else:
            kind = "symbol_or_flag"

    affected_files: set[str] = set()
    affected_endpoints: List[Dict[str, Any]] = []
    affected_clients: List[Dict[str, Any]] = []
    affected_events: List[Dict[str, Any]] = []
    affected_configs: List[Dict[str, Any]] = []
    affected_tests: List[Dict[str, Any]] = []

    with open_db(project_root, readonly=True, db_override=db_override) as conn:
        if kind == "route":
            route_part = clean.split(" ", 1)[-1] if " " in clean else clean
            norm = normalize_route_path(route_part)
            for r in conn.execute("SELECT * FROM api_endpoints WHERE normalized_path = ? OR route_path LIKE ?", (norm, f"%{route_part}%")).fetchall():
                affected_endpoints.append(dict(r))
                affected_files.add(r["file_path"])
            for r in conn.execute("SELECT * FROM api_clients WHERE normalized_path = ? OR raw_target LIKE ?", (norm, f"%{route_part}%")).fetchall():
                affected_clients.append(dict(r))
                affected_files.add(r["file_path"])
        elif kind == "topic":
            for r in conn.execute("SELECT * FROM events").fetchall():
                if topic_matches(r["topic_name"], clean) or topic_matches(clean, r["topic_name"]) or clean in r["topic_const"]:
                    affected_events.append(dict(r))
                    affected_files.add(r["file_path"])
        elif kind == "file":
            brief = get_file_brief(project_root, clean, db_override=db_override)
            if brief.get("found"):
                fpath = brief["file"]["path"]
                affected_files.add(fpath)
                for imp in brief["importers"]:
                    affected_files.add(imp["file_path"])
                for cl in brief["incoming_route_callers"]:
                    affected_clients.append(cl)
                    affected_files.add(cl["file_path"])
                affected_endpoints.extend(brief["endpoints"])
                for ev in brief["events"]:
                    for peer in conn.execute("SELECT * FROM events").fetchall():
                        if peer["file_path"] != fpath and (
                            topic_matches(peer["topic_name"], ev["topic_name"]) or topic_matches(ev["topic_name"], peer["topic_name"])
                        ):
                            affected_events.append(dict(peer))
                            affected_files.add(peer["file_path"])
        else:
            # Symbol, service name, or feature flag / config key
            for r in conn.execute("SELECT * FROM config_refs WHERE key_name LIKE ?", (f"%{clean}%",)).fetchall():
                affected_configs.append(dict(r))
                affected_files.add(r["file_path"])
            for r in conn.execute("SELECT * FROM symbols WHERE name LIKE ? LIMIT 25", (f"%{clean}%",)).fetchall():
                affected_files.add(r["file_path"])
            for r in conn.execute("SELECT * FROM calls WHERE callee_name LIKE ? LIMIT 40", (f"%{clean}%",)).fetchall():
                affected_files.add(r["caller_file"])

        # Collect linked tests for all affected files
        seen_tests = set()
        for af in sorted(affected_files):
            for tr in conn.execute("SELECT test_file, target_file, link_reason FROM test_links WHERE target_file = ?", (af,)).fetchall():
                if tr["test_file"] not in seen_tests:
                    seen_tests.add(tr["test_file"])
                    affected_tests.append(dict(tr))

        # Collect component names
        comps = set()
        for af in affected_files:
            row = conn.execute("SELECT component_key FROM files WHERE path = ?", (af,)).fetchone()
            if row and row["component_key"]:
                comps.add(row["component_key"])

    test_files_only = sorted({t["test_file"] for t in affected_tests if t["test_file"].endswith(".py")})
    pytest_hint = f"pytest {' '.join(test_files_only[:8])}" if test_files_only else ""

    return {
        "found": bool(affected_files or affected_endpoints or affected_clients or affected_events or affected_configs),
        "target": clean,
        "detected_type": kind,
        "affected_files": sorted(affected_files),
        "affected_components": sorted(comps),
        "endpoints": affected_endpoints[:30],
        "clients": affected_clients[:30],
        "events": affected_events[:30],
        "configs": affected_configs[:30],
        "tests": affected_tests[:30],
        "pytest_command": pytest_hint,
    }


def run_code_search(
    project_root: Path,
    query: str,
    scope: str = "all",
    limit: int = 25,
    db_override: Optional[Path] = None,
) -> List[Dict[str, Any]]:
    """Search code and memory using FTS5 with safe LIKE fallback."""
    if not db_exists(project_root, db_override):
        return []
    q = (query or "").strip()
    if not q:
        return []

    fts_expr = _fts_query_expr(q)
    results: List[Dict[str, Any]] = []
    with open_db(project_root, readonly=True, db_override=db_override) as conn:
        if scope in ("all", "code") and fts_expr:
            try:
                rows = conn.execute(
                    "SELECT entity_type, file_path, title, body FROM fts_code WHERE fts_code MATCH ? LIMIT ?",
                    (fts_expr, limit),
                ).fetchall()
                for r in rows:
                    results.append({"source": "code", **dict(r)})
            except Exception:
                pass

        if scope in ("all", "memory") and fts_expr:
            try:
                rows = conn.execute(
                    "SELECT entity_type, entity_id, title, body, files FROM fts_memory WHERE fts_memory MATCH ? LIMIT ?",
                    (fts_expr, limit),
                ).fetchall()
                for r in rows:
                    results.append({"source": "memory", **dict(r)})
            except Exception:
                pass

        if not results:
            like = f"%{q}%"
            for r in conn.execute(
                "SELECT 'symbol' AS entity_type, file_path, name AS title, signature AS body FROM symbols WHERE name LIKE ? OR signature LIKE ? LIMIT ?",
                (like, like, limit),
            ).fetchall():
                results.append({"source": "code", **dict(r)})
            for r in conn.execute(
                "SELECT 'endpoint' AS entity_type, file_path, http_method || ' ' || route_path AS title, handler_name AS body FROM api_endpoints WHERE route_path LIKE ? OR handler_name LIKE ? LIMIT ?",
                (like, like, limit),
            ).fetchall():
                results.append({"source": "code", **dict(r)})

    return results[:limit]


def get_architecture_map(
    project_root: Path,
    scope: str = "components",
    filter_name: str = "",
    db_override: Optional[Path] = None,
) -> Dict[str, Any]:
    """Return modular architectural views (components, models, routes, events, clients, flags, tests)."""
    if not db_exists(project_root, db_override):
        return {"initialized": False, "scope": scope, "items": []}

    sc = (scope or "components").strip().lower()
    flt = (filter_name or "").strip().lower()

    with open_db(project_root, readonly=True, db_override=db_override) as conn:
        if sc == "components":
            rows = conn.execute("SELECT * FROM components ORDER BY category, name").fetchall()
            items = []
            for r in rows:
                if flt and flt not in r["name"].lower() and flt not in r["key"].lower():
                    continue
                items.append(
                    {
                        "key": r["key"],
                        "name": r["name"],
                        "category": r["category"],
                        "layer": r["layer"],
                        "description": r["description"],
                        "files": json.loads(r["files_json"] or "[]"),
                        "models": json.loads(r["models_json"] or "[]"),
                        "endpoints": json.loads(r["endpoints_json"] or "[]"),
                        "dependencies": json.loads(r["dependencies_json"] or "[]"),
                        "dep_edges": json.loads(r["dep_edges_json"] or "[]"),
                    }
                )
            return {"initialized": True, "scope": sc, "items": items}

        if sc == "models":
            rows = conn.execute("SELECT * FROM db_models ORDER BY class_name").fetchall()
            items = []
            for r in rows:
                if flt and flt not in r["class_name"].lower() and flt not in r["table_name"].lower():
                    continue
                items.append(
                    {
                        "class_name": r["class_name"],
                        "table_name": r["table_name"],
                        "file_path": r["file_path"],
                        "lineno": r["lineno"],
                        "columns": json.loads(r["columns_json"] or "[]"),
                        "foreign_keys": json.loads(r["foreign_keys_json"] or "[]"),
                        "relationships": json.loads(r["relationships_json"] or "[]"),
                    }
                )
            return {"initialized": True, "scope": sc, "items": items}

        if sc == "routes":
            rows = conn.execute("SELECT * FROM api_endpoints ORDER BY file_path, lineno").fetchall()
            items = [dict(r) for r in rows if not flt or flt in r["route_path"].lower() or flt in r["handler_name"].lower()]
            return {"initialized": True, "scope": sc, "items": items}

        if sc == "clients":
            rows = conn.execute("SELECT * FROM api_clients ORDER BY file_path, lineno").fetchall()
            items = [dict(r) for r in rows if not flt or flt in r["normalized_path"].lower() or flt in r["file_path"].lower()]
            return {"initialized": True, "scope": sc, "items": items}

        if sc == "events":
            rows = conn.execute("SELECT * FROM events ORDER BY topic_name, direction").fetchall()
            items = [dict(r) for r in rows if not flt or flt in r["topic_name"].lower() or flt in r["topic_const"].lower()]
            return {"initialized": True, "scope": sc, "items": items}

        if sc == "flags":
            rows = conn.execute("SELECT * FROM config_refs ORDER BY kind, key_name").fetchall()
            items = [dict(r) for r in rows if not flt or flt in r["key_name"].lower() or flt in r["file_path"].lower()]
            return {"initialized": True, "scope": sc, "items": items}

        if sc == "tests":
            rows = conn.execute("SELECT * FROM test_links ORDER BY test_file").fetchall()
            items = [dict(r) for r in rows if not flt or flt in r["test_file"].lower() or flt in r["target_file"].lower()]
            return {"initialized": True, "scope": sc, "items": items}

        rows = conn.execute("SELECT path, lang, line_count, component_key, purpose FROM files ORDER BY path").fetchall()
        return {"initialized": True, "scope": "files", "items": [dict(r) for r in rows]}


def get_dependency_graph(
    project_root: Path,
    db_override: Optional[Path] = None,
) -> Dict[str, Any]:
    """Return graph {nodes, edges} for interactive SVG/Canvas visualization."""
    if not db_exists(project_root, db_override):
        return {"nodes": [], "edges": []}

    with open_db(project_root, readonly=True, db_override=db_override) as conn:
        rows = conn.execute("SELECT * FROM components ORDER BY category, name").fetchall()

    nodes: List[Dict[str, Any]] = []
    edges: List[Dict[str, Any]] = []
    for r in rows:
        files = json.loads(r["files_json"] or "[]")
        models = json.loads(r["models_json"] or "[]")
        endpoints = json.loads(r["endpoints_json"] or "[]")
        dep_edges = json.loads(r["dep_edges_json"] or "[]")
        nodes.append(
            {
                "id": r["key"],
                "name": r["name"],
                "category": r["category"],
                "layer": r["layer"],
                "file_count": len(files),
                "model_count": len(models),
                "endpoint_count": len(endpoints),
            }
        )
        for edge in dep_edges:
            edges.append(
                {
                    "source": r["key"],
                    "target": edge["target"],
                    "type": edge["type"],
                    "label": edge.get("label", ""),
                }
            )
    return {"nodes": nodes, "edges": edges}
