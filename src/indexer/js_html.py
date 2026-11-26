"""Frontend JS/TS/HTML extractor for fetch/WS/form API calls, symbols, imports, and feature flags."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any, Dict, List

from src.indexer.python_ast import normalize_route_path

MAX_FRONTEND_BYTES = 512 * 1024

JS_IMPORT_RE = re.compile(r"""import\s+(?:.+?\s+from\s+)?["']([^"']+)["']""")
HTML_SCRIPT_RE = re.compile(r"""<script[^>]+src=["']([^"']+)["']""", re.IGNORECASE)
JS_FUNC_RE = re.compile(r"""(?:export\s+)?(?:async\s+)?function\s+([A-Za-z_$][A-Za-z0-9_$]*)\s*\(([^)]*)\)""")
JS_CLASS_RE = re.compile(r"""(?:export\s+)?class\s+([A-Za-z_$][A-Za-z0-9_$]*)""")

FETCH_TEMPLATE_RE = re.compile(
    r"""(?:fetch|apiFetch|apiRequest|requestJson|axios\.(?:get|post|put|delete|patch)|apiClient\.(?:get|post|put|delete|patch))\s*\(\s*([`'"])([^`'"]+)\1"""
)
FETCH_CONCAT_RE = re.compile(
    r"""(?:fetch|apiFetch|apiRequest)\s*\(\s*["']([^"']+)["']\s*\+"""
)
WS_RE = re.compile(r"""new\s+(?:WebSocket|EventSource)\s*\(\s*([`'"])([^`'"]+)\1""")
FORM_ACTION_RE = re.compile(r"""<form[^>]+action=["']([^"']+)["']""", re.IGNORECASE)

FLAG_ATTR_RE = re.compile(r"""data-(?:feature|flag)=["']([A-Za-z0-9_.\-]+)["']""", re.IGNORECASE)
FLAG_FN_RE = re.compile(
    r"""(?:isFeatureEnabled|hasFeature|isFlagEnabled|featureEnabled)\s*\(\s*["']([A-Za-z0-9_.\-]+)["']"""
)
FLAG_PROP_RE = re.compile(r"""(?:featureFlags|feature_flags|flags)\s*(?:\[['"]([A-Za-z0-9_.\-]+)['"]\]|\.([A-Za-z0-9_]+))""")


def _line_no(text: str, pos: int) -> int:
    return text.count("\n", 0, pos) + 1


def parse_frontend_file(rel_path: str, text: str, lang: str) -> Dict[str, Any]:
    """Extract symbols, script/ES imports, API calls, and feature flags from JS/TS/HTML."""
    symbols: List[Dict[str, Any]] = []
    dependencies: List[Dict[str, Any]] = []
    api_clients: List[Dict[str, Any]] = []
    config_refs: List[Dict[str, Any]] = []

    if len(text.encode("utf-8", errors="ignore")) > MAX_FRONTEND_BYTES or rel_path.endswith(".min.js"):
        return {
            "purpose": "",
            "symbols": symbols,
            "calls": [],
            "dependencies": dependencies,
            "db_models": [],
            "api_endpoints": [],
            "api_clients": api_clients,
            "events": [],
            "config_refs": config_refs,
        }

    if lang in ("javascript", "typescript"):
        for m in JS_IMPORT_RE.finditer(text):
            dependencies.append(
                {
                    "file_path": rel_path,
                    "target_module": m.group(1),
                    "imported_symbols": "",
                    "lineno": _line_no(text, m.start()),
                }
            )
        for m in JS_FUNC_RE.finditer(text):
            ln = _line_no(text, m.start())
            symbols.append(
                {
                    "file_path": rel_path,
                    "name": m.group(1),
                    "qualname": m.group(1),
                    "kind": "js_function",
                    "signature": f"function {m.group(1)}({m.group(2).strip()})",
                    "docstring": "",
                    "lineno": ln,
                    "end_lineno": ln,
                }
            )
        for m in JS_CLASS_RE.finditer(text):
            ln = _line_no(text, m.start())
            symbols.append(
                {
                    "file_path": rel_path,
                    "name": m.group(1),
                    "qualname": m.group(1),
                    "kind": "js_class",
                    "signature": f"class {m.group(1)}",
                    "docstring": "",
                    "lineno": ln,
                    "end_lineno": ln,
                }
            )
    elif lang == "html":
        for m in HTML_SCRIPT_RE.finditer(text):
            dependencies.append(
                {
                    "file_path": rel_path,
                    "target_module": m.group(1),
                    "imported_symbols": "script",
                    "lineno": _line_no(text, m.start()),
                }
            )
        for m in FORM_ACTION_RE.finditer(text):
            raw = m.group(1).strip()
            if raw.startswith(("/", "http://", "https://")):
                api_clients.append(
                    {
                        "file_path": rel_path,
                        "caller_symbol": "<form>",
                        "client_kind": "html_form",
                        "http_method": "POST",
                        "target_service": "",
                        "raw_target": raw,
                        "normalized_path": normalize_route_path(raw),
                        "lineno": _line_no(text, m.start()),
                    }
                )

    seen_calls = set()
    for pattern, ckind in ((FETCH_TEMPLATE_RE, "js_fetch"), (WS_RE, "js_websocket")):
        for m in pattern.finditer(text):
            raw = m.group(2).strip()
            if not (raw.startswith(("/", "http://", "https://", "ws://", "wss://")) or "${" in raw):
                continue
            norm = normalize_route_path(raw)
            ln = _line_no(text, m.start())
            key = (ln, norm)
            if norm and key not in seen_calls:
                seen_calls.add(key)
                api_clients.append(
                    {
                        "file_path": rel_path,
                        "caller_symbol": "",
                        "client_kind": ckind,
                        "http_method": "WS" if ckind == "js_websocket" else "FETCH",
                        "target_service": "",
                        "raw_target": raw,
                        "normalized_path": norm,
                        "lineno": ln,
                    }
                )

    for m in FETCH_CONCAT_RE.finditer(text):
        raw = m.group(1).strip()
        if raw.startswith("/"):
            norm = normalize_route_path(raw + "{*}")
            ln = _line_no(text, m.start())
            key = (ln, norm)
            if norm and key not in seen_calls:
                seen_calls.add(key)
                api_clients.append(
                    {
                        "file_path": rel_path,
                        "caller_symbol": "",
                        "client_kind": "js_fetch",
                        "http_method": "FETCH",
                        "target_service": "",
                        "raw_target": raw + "...",
                        "normalized_path": norm,
                        "lineno": ln,
                    }
                )

    seen_flags = set()
    for pat in (FLAG_ATTR_RE, FLAG_FN_RE, FLAG_PROP_RE):
        for m in pat.finditer(text):
            fname = next((g for g in m.groups() if g), "")
            if not fname:
                continue
            ln = _line_no(text, m.start())
            if (fname, ln) not in seen_flags:
                seen_flags.add((fname, ln))
                config_refs.append(
                    {
                        "file_path": rel_path,
                        "key_name": fname,
                        "kind": "feature_flag",
                        "default_value": "",
                        "is_secret": 0,
                        "symbol": "",
                        "lineno": ln,
                    }
                )

    return {
        "purpose": "",
        "symbols": symbols,
        "calls": [],
        "dependencies": dependencies,
        "db_models": [],
        "api_endpoints": [],
        "api_clients": api_clients,
        "events": [],
        "config_refs": config_refs,
    }
