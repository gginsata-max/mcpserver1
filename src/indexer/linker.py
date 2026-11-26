"""Post-parse linking: EventBus resolution, test mapping, and generic component graph synthesis."""

from __future__ import annotations

import datetime
import json
import sqlite3
from pathlib import Path
from typing import Any, Dict, List, Set, Tuple


def topic_matches(pattern: str, topic: str) -> bool:
    """Match AMQP/EventBus wildcard patterns (# and *) against concrete topic names."""
    p = (pattern or "").strip()
    t = (topic or "").strip()
    if not p or not t:
        return False
    if p == t:
        return True
    p_parts = p.split(".")
    t_parts = t.split(".")
    i = j = 0
    while i < len(p_parts) and j < len(t_parts):
        if p_parts[i] == "#":
            return True
        if p_parts[i] == "*" or p_parts[i] == t_parts[j]:
            i += 1
            j += 1
        else:
            return False
    if i < len(p_parts) and p_parts[i] == "#":
        return True
    return i == len(p_parts) and j == len(t_parts)


def classify_generic_component(rel_path: str) -> Tuple[str, str, str, str, str]:
    """Classify any file path into a generic architectural component without project-specific hardcoding."""
    posix = Path(rel_path).as_posix()
    parts = Path(posix).parts
    lower = posix.lower()

    if len(parts) >= 2 and parts[0].lower() in ("tests", "test"):
        return ("tests", "Test Suite", "Quality Assurance", "Testing", f"Automated tests under {parts[0]}/")

    for idx, part in enumerate(parts[:-1]):
        pl = part.lower()
        if pl in ("services", "microservices", "apps", "modules", "plugins", "packages") and idx + 1 < len(parts) - 1:
            svc = parts[idx + 1]
            return (
                f"svc_{svc}",
                svc.replace("_", " ").replace("-", " ").title(),
                "Service" if pl in ("services", "microservices", "apps") else "Module",
                "Backend / Service",
                f"Component rooted at {'/'.join(parts[: idx + 2])}/",
            )

    if any(seg in lower for seg in ("/static/", "/frontend/", "/templates/", "/public/")) or posix.endswith((".html", ".js", ".ts")):
        return ("frontend_ui", "Frontend UI", "Presentation", "Web Frontend", "Browser templates, scripts, and UI logic.")

    if len(parts) >= 2:
        top = parts[0]
        if len(parts) >= 3 and parts[1].lower() not in ("__pycache__",):
            key = f"pkg_{top}_{parts[1]}".lower()
            name = f"{top}/{parts[1]}"
        else:
            key = f"pkg_{top}".lower()
            name = top.replace("_", " ").title()
        return (key, name, "Package", "Application", f"Modules under {name}")

    return ("root_entry", "Root Entrypoints", "Core", "Application", "Top-level entrypoints and scripts.")


def is_test_file(rel_path: str) -> bool:
    """Return True if a file path is an automated test module."""
    p = Path(rel_path)
    name = p.name.lower()
    parts = [part.lower() for part in p.parts]
    return (
        "tests" in parts
        or "test" in parts
        or name.startswith("test_")
        or name.endswith(("_test.py", ".spec.js", ".test.js", ".spec.ts", ".test.ts"))
    )


def resolve_and_link(conn: sqlite3.Connection) -> Dict[str, int]:
    """Resolve EventBus constants, build test_links, and synthesize generic component dependency graph."""
    cur = conn.cursor()
    now = datetime.datetime.now(datetime.timezone.utc).replace(microsecond=0).isoformat()

    # 1. Resolve TOPIC_* / EVENT_* constant names to concrete strings
    const_map: Dict[str, str] = {}
    for row in cur.execute("SELECT topic_const, topic_name FROM events WHERE direction = 'define'").fetchall():
        if row["topic_const"] and row["topic_name"]:
            const_map[row["topic_const"]] = row["topic_name"]

    for row in cur.execute("SELECT id, topic_const, topic_name FROM events WHERE direction != 'define'").fetchall():
        const_key = row["topic_const"] or row["topic_name"]
        resolved = const_map.get(const_key)
        if resolved and resolved != row["topic_name"]:
            cur.execute("UPDATE events SET topic_name = ? WHERE id = ?", (resolved, row["id"]))

    # 2. Update component_key on all files
    all_files = cur.execute("SELECT path FROM files").fetchall()
    file_comp: Dict[str, str] = {}
    comp_meta: Dict[str, Dict[str, Any]] = {}
    for row in all_files:
        fpath = row["path"]
        key, name, cat, layer, desc = classify_generic_component(fpath)
        file_comp[fpath] = key
        cur.execute("UPDATE files SET component_key = ? WHERE path = ?", (key, fpath))
        if key not in comp_meta:
            comp_meta[key] = {
                "key": key,
                "name": name,
                "category": cat,
                "layer": layer,
                "description": desc,
                "files": [],
                "models": [],
                "endpoints": [],
                "edges": set(),
            }
        comp_meta[key]["files"].append(fpath)

    # 3. Build test_links (tests -> source files)
    cur.execute("DELETE FROM test_links")
    source_files = [f["path"] for f in all_files if not is_test_file(f["path"])]
    source_by_stem: Dict[str, List[str]] = {}
    module_index: Dict[str, str] = {}
    for sf in source_files:
        stem = Path(sf).stem.lower()
        source_by_stem.setdefault(stem, []).append(sf)
        mod = sf.replace("/", ".").removesuffix(".py").removesuffix(".__init__")
        module_index[mod] = sf

    ep_by_path: Dict[str, List[str]] = {}
    for ep in cur.execute("SELECT file_path, normalized_path FROM api_endpoints").fetchall():
        ep_by_path.setdefault(ep["normalized_path"], []).append(ep["file_path"])

    test_files = [f["path"] for f in all_files if is_test_file(f["path"])]
    seen_links: Set[Tuple[str, str, str]] = set()
    for tf in test_files:
        # Link via imports
        for dep in cur.execute("SELECT target_module FROM dependencies WHERE file_path = ?", (tf,)).fetchall():
            mod = dep["target_module"].lstrip(".")
            if mod in module_index:
                pair = (tf, module_index[mod], "import")
                if pair not in seen_links:
                    seen_links.add(pair)
        # Link via API client calls inside tests
        for cl in cur.execute("SELECT normalized_path FROM api_clients WHERE file_path = ?", (tf,)).fetchall():
            for target_f in ep_by_path.get(cl["normalized_path"], []):
                pair = (tf, target_f, "api_call")
                if pair not in seen_links:
                    seen_links.add(pair)
        # Link via filename/service token match
        tokens = [tok for tok in Path(tf).stem.lower().replace("test_", "").split("_") if len(tok) > 3]
        for tok in tokens:
            for sf in source_files:
                if f"/{tok}_service/" in sf.lower() or f"/{tok}/" in sf.lower() or Path(sf).stem.lower() == tok:
                    pair = (tf, sf, f"name:{tok}")
                    if pair not in seen_links:
                        seen_links.add(pair)

    for tf, sf, reason in sorted(seen_links):
        cur.execute(
            "INSERT INTO test_links (test_file, target_file, link_reason) VALUES (?, ?, ?)",
            (tf, sf, reason),
        )

    # 4. Synthesize components and typed inter-component edges
    table_to_comp: Dict[str, str] = {}
    for m in cur.execute("SELECT file_path, class_name, table_name, foreign_keys_json FROM db_models").fetchall():
        ckey = file_comp.get(m["file_path"])
        if not ckey or ckey not in comp_meta:
            continue
        fks = json.loads(m["foreign_keys_json"] or "[]")
        comp_meta[ckey]["models"].append(
            {"class_name": m["class_name"], "table_name": m["table_name"], "file_path": m["file_path"], "foreign_keys": fks}
        )
        table_to_comp[m["table_name"].lower()] = ckey

    for ep in cur.execute("SELECT file_path, http_method, route_path, normalized_path, handler_name FROM api_endpoints").fetchall():
        ckey = file_comp.get(ep["file_path"])
        if ckey and ckey in comp_meta:
            comp_meta[ckey]["endpoints"].append(
                {
                    "method": ep["http_method"],
                    "path": ep["route_path"],
                    "normalized_path": ep["normalized_path"],
                    "handler": ep["handler_name"],
                    "file_path": ep["file_path"],
                }
            )

    # Edges: FK
    for ckey, cdata in comp_meta.items():
        for m in cdata["models"]:
            for fk in m.get("foreign_keys", []):
                ref_tbl = fk.get("references", "").split(".")[0].lower()
                tcomp = table_to_comp.get(ref_tbl)
                if tcomp and tcomp != ckey:
                    cdata["edges"].add((tcomp, "fk", ref_tbl))

    # Edges: Import
    for dep in cur.execute("SELECT file_path, target_module FROM dependencies").fetchall():
        scomp = file_comp.get(dep["file_path"])
        tfile = module_index.get(dep["target_module"].lstrip("."))
        tcomp = file_comp.get(tfile) if tfile else None
        if scomp and tcomp and scomp != tcomp:
            comp_meta[scomp]["edges"].add((tcomp, "import", dep["target_module"]))

    # Edges: HTTP / Frontend API
    for cl in cur.execute("SELECT file_path, client_kind, normalized_path, target_service FROM api_clients").fetchall():
        scomp = file_comp.get(cl["file_path"])
        if not scomp or scomp not in comp_meta:
            continue
        etype = "frontend_api" if cl["client_kind"].startswith("js_") or cl["client_kind"] == "html_form" else "http"
        matched = False
        for target_f in ep_by_path.get(cl["normalized_path"], []):
            tcomp = file_comp.get(target_f)
            if tcomp and tcomp != scomp:
                comp_meta[scomp]["edges"].add((tcomp, etype, cl["normalized_path"]))
                matched = True
        if not matched and cl["target_service"]:
            ts = cl["target_service"].strip().lower()
            for cand in (f"svc_{ts}", f"svc_{ts}_service"):
                if cand in comp_meta and cand != scomp:
                    comp_meta[scomp]["edges"].add((cand, etype, cl["normalized_path"] or ts))
                    break

    # Edges: EventBus pub -> sub (including wildcard match)
    pubs = cur.execute("SELECT file_path, topic_name FROM events WHERE direction = 'publish'").fetchall()
    subs = cur.execute("SELECT file_path, topic_name FROM events WHERE direction = 'subscribe'").fetchall()
    for p in pubs:
        scomp = file_comp.get(p["file_path"])
        if not scomp or scomp not in comp_meta:
            continue
        for s in subs:
            tcomp = file_comp.get(s["file_path"])
            if tcomp and tcomp != scomp and topic_matches(s["topic_name"], p["topic_name"]):
                comp_meta[scomp]["edges"].add((tcomp, "event", p["topic_name"]))

    cur.execute("DELETE FROM components")
    for ckey, c in comp_meta.items():
        edges_list = sorted(
            [{"target": tgt, "type": etype, "label": lbl} for tgt, etype, lbl in c["edges"]],
            key=lambda x: (x["type"], x["target"], x["label"]),
        )
        dep_names = sorted({comp_meta[tgt]["name"] for tgt, _, _ in c["edges"] if tgt in comp_meta})
        cur.execute(
            """
            INSERT INTO components (
                key, name, category, layer, description,
                files_json, models_json, endpoints_json, dependencies_json, dep_edges_json, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                c["key"],
                c["name"],
                c["category"],
                c["layer"],
                c["description"],
                json.dumps(c["files"]),
                json.dumps(c["models"]),
                json.dumps(c["endpoints"]),
                json.dumps(dep_names),
                json.dumps(edges_list),
                now,
            ),
        )

    return {"components": len(comp_meta), "test_links": len(seen_links)}
