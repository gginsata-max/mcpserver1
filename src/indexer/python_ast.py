"""Deep recursive Python AST extractor for routes, models, calls, HTTP clients, EventBus, and config."""

from __future__ import annotations

import ast
import re
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

ROUTE_METHODS = {"get", "post", "put", "delete", "patch", "options", "head", "websocket", "api_route", "route"}
VALID_HTTP_VERBS = {"GET", "POST", "PUT", "PATCH", "DELETE", "HEAD", "OPTIONS"}
HTTP_CALL_METHODS = {"get", "post", "put", "delete", "patch", "request", "request_json", "request_raw", "head", "options"}
EVENT_PUB_METHODS = {"publish", "emit", "dispatch", "send_event"}
EVENT_SUB_METHODS = {"subscribe", "on", "listen", "register_handler"}
FLAG_HELPERS = {"is_enabled", "is_feature_enabled", "feature_flag", "require_feature", "has_feature", "check_feature"}
SECRET_KEY_WORDS = ("key", "secret", "token", "pass", "pwd", "auth", "private", "credential")


def normalize_route_path(raw: str) -> str:
    """Normalize API/URL paths so {id}, <id>, ${id}, and :id all map to {*}."""
    s = (raw or "").strip()
    if not s:
        return ""
    if "?" in s:
        s = s.split("?", 1)[0]
    if "://" in s:
        parts = s.split("://", 1)[1]
        slash_idx = parts.find("/")
        s = parts[slash_idx:] if slash_idx != -1 else "/"
    s = re.sub(r"\$\{[^}]+\}", "{*}", s)
    s = re.sub(r"\{[^}]+\}", "{*}", s)
    s = re.sub(r"<[^>]+>", "{*}", s)
    s = re.sub(r"(?<=/):[A-Za-z_][A-Za-z0-9_]*", "{*}", s)
    if not s.startswith("/"):
        s = "/" + s
    if len(s) > 1:
        s = s.rstrip("/")
    return s


def _expr_to_path_str(node: Optional[ast.AST]) -> str:
    if node is None:
        return ""
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    if isinstance(node, ast.JoinedStr):
        parts: List[str] = []
        for val in node.values:
            if isinstance(val, ast.Constant) and isinstance(val.value, str):
                parts.append(val.value)
            elif isinstance(val, ast.FormattedValue):
                parts.append("{*}")
        return "".join(parts)
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add):
        left = _expr_to_path_str(node.left)
        right = _expr_to_path_str(node.right)
        if left or right:
            return f"{left}{right}"
    return ""


def _get_kwarg(call: ast.Call, name: str) -> Optional[ast.AST]:
    for kw in call.keywords:
        if kw.arg == name:
            return kw.value
    return None


def _attr_chain(node: ast.AST) -> str:
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        base = _attr_chain(node.value)
        return f"{base}.{node.attr}" if base else node.attr
    return ""


class _PythonVisitor(ast.NodeVisitor):
    def __init__(self, rel_path: str) -> None:
        self.rel_path = rel_path
        self.scope: List[str] = []
        self.router_prefixes: Dict[str, str] = {}
        self.symbols: List[Dict[str, Any]] = []
        self.calls: List[Dict[str, Any]] = []
        self.dependencies: List[Dict[str, Any]] = []
        self.db_models: List[Dict[str, Any]] = []
        self.api_endpoints: List[Dict[str, Any]] = []
        self.api_clients: List[Dict[str, Any]] = []
        self.events: List[Dict[str, Any]] = []
        self.config_refs: List[Dict[str, Any]] = []

    def _cur_scope(self) -> str:
        return ".".join(self.scope) if self.scope else "<module>"

    def visit_Import(self, node: ast.Import) -> None:
        for alias in node.names:
            self.dependencies.append(
                {
                    "file_path": self.rel_path,
                    "target_module": alias.name,
                    "imported_symbols": alias.asname or alias.name,
                    "lineno": node.lineno,
                }
            )

    def visit_ImportFrom(self, node: ast.ImportFrom) -> None:
        mod = node.module or ""
        if node.level and not mod:
            mod = "." * node.level
        elif node.level:
            mod = ("." * node.level) + mod
        names = ", ".join(a.name for a in node.names)
        self.dependencies.append(
            {
                "file_path": self.rel_path,
                "target_module": mod,
                "imported_symbols": names,
                "lineno": node.lineno,
            }
        )

    def visit_Assign(self, node: ast.Assign) -> None:
        # Capture APIRouter(prefix=...) / Blueprint(..., url_prefix=...)
        if isinstance(node.value, ast.Call):
            fn_name = _attr_chain(node.value.func).split(".")[-1]
            if fn_name in ("APIRouter", "Blueprint"):
                pref_node = _get_kwarg(node.value, "prefix") or _get_kwarg(node.value, "url_prefix")
                pref = _expr_to_path_str(pref_node)
                for tgt in node.targets:
                    if isinstance(tgt, ast.Name) and pref:
                        self.router_prefixes[tgt.id] = pref

        # Capture TOPIC_*/EVENT_*/CHANNEL_* constants and FEATURE_* constants
        for tgt in node.targets:
            if isinstance(tgt, ast.Name):
                uname = tgt.id
                if uname.startswith(("TOPIC_", "EVENT_", "CHANNEL_")):
                    val = _expr_to_path_str(node.value)
                    if val:
                        self.events.append(
                            {
                                "file_path": self.rel_path,
                                "symbol": self._cur_scope(),
                                "direction": "define",
                                "topic_const": uname,
                                "topic_name": val,
                                "lineno": node.lineno,
                            }
                        )
                elif uname.startswith("FEATURE_") and isinstance(node.value, ast.Constant):
                    self.config_refs.append(
                        {
                            "file_path": self.rel_path,
                            "key_name": str(node.value.value) if isinstance(node.value.value, str) else uname,
                            "kind": "feature_flag",
                            "default_value": str(node.value.value),
                            "is_secret": 0,
                            "symbol": self._cur_scope(),
                            "lineno": node.lineno,
                        }
                    )
                elif any(tag in uname for tag in ("CALL_MATRIX", "SERVICE_URLS", "SERVICE_MAP")) and isinstance(
                    node.value, ast.Dict
                ):
                    self._extract_call_matrix(uname, node.value, node.lineno)

        self.generic_visit(node)

    def _extract_call_matrix(self, matrix_name: str, dict_node: ast.Dict, lineno: int) -> None:
        for k_node, v_node in zip(dict_node.keys, dict_node.values):
            caller_key = _expr_to_path_str(k_node)
            if isinstance(v_node, ast.Dict):
                for target_k, rule_v in zip(v_node.keys, v_node.values):
                    target_svc = _expr_to_path_str(target_k)
                    if target_svc:
                        self.api_clients.append(
                            {
                                "file_path": self.rel_path,
                                "caller_symbol": f"{matrix_name}:{caller_key}",
                                "client_kind": "service_policy",
                                "http_method": "POLICY",
                                "target_service": target_svc,
                                "raw_target": f"{caller_key}->{target_svc}",
                                "normalized_path": f"/service/{target_svc}",
                                "lineno": getattr(target_k, "lineno", lineno),
                            }
                        )
            elif isinstance(v_node, ast.Constant) and isinstance(v_node.value, str):
                self.api_clients.append(
                    {
                        "file_path": self.rel_path,
                        "caller_symbol": matrix_name,
                        "client_kind": "service_map",
                        "http_method": "MAP",
                        "target_service": caller_key,
                        "raw_target": v_node.value,
                        "normalized_path": normalize_route_path(v_node.value),
                        "lineno": lineno,
                    }
                )

    def visit_ClassDef(self, node: ast.ClassDef) -> None:
        c_doc = ast.get_docstring(node) or ""
        qual = f"{self._cur_scope()}.{node.name}" if self.scope else node.name
        table_name: Optional[str] = None
        columns: List[Dict[str, str]] = []
        fks: List[Dict[str, str]] = []
        rels: List[Dict[str, str]] = []
        is_settings = any("Settings" in ast.unparse(b) for b in node.bases)

        for item in node.body:
            if isinstance(item, ast.Assign):
                val_str = ast.unparse(item.value) if item.value else ""
                for tgt in item.targets:
                    if not isinstance(tgt, ast.Name):
                        continue
                    if tgt.id == "__tablename__" and isinstance(item.value, ast.Constant) and isinstance(item.value.value, str):
                        table_name = item.value.value
                    elif "Column(" in val_str or "mapped_column(" in val_str:
                        col_name = tgt.id
                        self._collect_col_meta(col_name, "", val_str, columns, fks, rels)
                    elif "relationship(" in val_str:
                        rels.append({"name": tgt.id, "details": val_str})
                    elif is_settings:
                        self._add_config_ref(tgt.id, "settings", val_str, item.lineno)
            elif isinstance(item, ast.AnnAssign) and isinstance(item.target, ast.Name):
                col_name = item.target.id
                ann_str = ast.unparse(item.annotation) if item.annotation else ""
                val_str = ast.unparse(item.value) if item.value else ""
                if is_settings:
                    self._add_config_ref(col_name, "settings", val_str, item.lineno)
                elif table_name or "Mapped[" in ann_str or "Column(" in val_str or "mapped_column(" in val_str or "relationship(" in val_str:
                    self._collect_col_meta(col_name, ann_str, val_str, columns, fks, rels)

        if table_name:
            self.db_models.append(
                {
                    "file_path": self.rel_path,
                    "class_name": node.name,
                    "table_name": table_name,
                    "columns": columns,
                    "foreign_keys": fks,
                    "relationships": rels,
                    "docstring": c_doc,
                    "lineno": node.lineno,
                }
            )

        self.symbols.append(
            {
                "file_path": self.rel_path,
                "name": node.name,
                "qualname": qual,
                "kind": "model" if table_name else "class",
                "signature": f"class {node.name}",
                "docstring": c_doc,
                "lineno": node.lineno,
                "end_lineno": getattr(node, "end_lineno", node.lineno),
            }
        )

        self.scope.append(node.name)
        self.generic_visit(node)
        self.scope.pop()

    @staticmethod
    def _collect_col_meta(
        col_name: str,
        ann_str: str,
        val_str: str,
        columns: List[Dict[str, str]],
        fks: List[Dict[str, str]],
        rels: List[Dict[str, str]],
    ) -> None:
        if "ForeignKey(" in val_str:
            part = val_str.split("ForeignKey(", 1)[1].split(")", 1)[0].strip("\"' ")
            fks.append({"column": col_name, "references": part})
        elif "ForeignKey" in ann_str:
            fks.append({"column": col_name, "references": ann_str})
        if "relationship(" in val_str:
            rels.append({"name": col_name, "details": val_str})
        col_type = ann_str.replace("Mapped[", "").rstrip("]") if ann_str else ""
        if not col_type and "Column(" in val_str:
            inner = val_str.split("Column(", 1)[1].split(",", 1)[0].split(")", 1)[0].strip()
            col_type = inner
        columns.append({"name": col_name, "type": col_type, "details": val_str[:160]})

    def _add_config_ref(self, key_name: str, kind: str, default_val: str, lineno: int) -> None:
        is_sec = 1 if any(w in key_name.lower() for w in SECRET_KEY_WORDS) else 0
        self.config_refs.append(
            {
                "file_path": self.rel_path,
                "key_name": key_name,
                "kind": kind,
                "default_value": "********" if is_sec and default_val else default_val[:120],
                "is_secret": is_sec,
                "symbol": self._cur_scope(),
                "lineno": lineno,
            }
        )

    def _visit_func(self, node: ast.FunctionDef | ast.AsyncFunctionDef) -> None:
        is_async = isinstance(node, ast.AsyncFunctionDef)
        kind = "method" if (self.scope and any(s["qualname"] == self._cur_scope() and s["kind"] in ("class", "model") for s in self.symbols)) else (
            "async_function" if is_async else "function"
        )
        qual = f"{self._cur_scope()}.{node.name}" if self.scope else node.name
        args_list = []
        for a in node.args.args:
            arg_s = a.arg
            if a.annotation:
                arg_s += f": {ast.unparse(a.annotation)}"
            args_list.append(arg_s)
        sig = f"{'async ' if is_async else ''}def {node.name}({', '.join(args_list)})"
        f_doc = ast.get_docstring(node) or ""

        self.symbols.append(
            {
                "file_path": self.rel_path,
                "name": node.name,
                "qualname": qual,
                "kind": kind,
                "signature": sig,
                "docstring": f_doc,
                "lineno": node.lineno,
                "end_lineno": getattr(node, "end_lineno", node.lineno),
            }
        )

        # Extract FastAPI/Starlette/Flask route decorators at ANY nesting depth
        for dec in node.decorator_list:
            if not isinstance(dec, ast.Call) or not isinstance(dec.func, ast.Attribute):
                continue
            method_attr = dec.func.attr.lower()
            if method_attr not in ROUTE_METHODS:
                continue
            obj_name = _attr_chain(dec.func.value)
            prefix = self.router_prefixes.get(obj_name, "")
            raw_path = _expr_to_path_str(dec.args[0]) if dec.args else "/"
            if not raw_path:
                raw_path = _expr_to_path_str(_get_kwarg(dec, "path")) or "/"
            full_path = f"{prefix.rstrip('/')}/{raw_path.lstrip('/')}" if prefix else raw_path
            methods = [method_attr.upper()]
            if method_attr in ("route", "api_route"):
                kw_methods = _get_kwarg(dec, "methods")
                if isinstance(kw_methods, (ast.List, ast.Tuple)):
                    extracted = [
                        elt.value.upper()
                        for elt in kw_methods.elts
                        if isinstance(elt, ast.Constant) and isinstance(elt.value, str)
                    ]
                    if extracted:
                        methods = extracted
            for http_m in methods:
                self.api_endpoints.append(
                    {
                        "file_path": self.rel_path,
                        "http_method": http_m,
                        "route_path": full_path,
                        "normalized_path": normalize_route_path(full_path),
                        "handler_name": qual,
                        "service_name": "",
                        "docstring": f_doc,
                        "lineno": node.lineno,
                    }
                )

        self.scope.append(node.name)
        self.generic_visit(node)
        self.scope.pop()

    def visit_FunctionDef(self, node: ast.FunctionDef) -> None:
        self._visit_func(node)

    def visit_AsyncFunctionDef(self, node: ast.AsyncFunctionDef) -> None:
        self._visit_func(node)

    def visit_Call(self, node: ast.Call) -> None:
        callee = _attr_chain(node.func)
        if callee:
            self.calls.append(
                {
                    "caller_file": self.rel_path,
                    "caller_symbol": self._cur_scope(),
                    "callee_name": callee,
                    "lineno": node.lineno,
                }
            )

        tail = callee.split(".")[-1].lower() if callee else ""

        # include_router(router, prefix="/...")
        if tail == "include_router" and node.args:
            pref = _expr_to_path_str(_get_kwarg(node, "prefix"))
            router_arg = _attr_chain(node.args[0])
            if pref and router_arg:
                self.router_prefixes[router_arg] = pref

        # Outgoing HTTP client calls
        if tail in HTTP_CALL_METHODS and callee and any(
            hint in callee.lower() for hint in ("client", "http", "httpx", "requests", "session", "aiohttp")
        ):
            self._extract_http_client_call(node, tail, callee)

        # EventBus publish / subscribe
        if tail in EVENT_PUB_METHODS and node.args:
            self._extract_event_call(node, "publish")
        elif tail in EVENT_SUB_METHODS and node.args:
            self._extract_event_call(node, "subscribe")

        # Config / Env / Feature Flags
        if callee in ("os.getenv", "os.environ.get") and node.args:
            key = _expr_to_path_str(node.args[0])
            default_val = _expr_to_path_str(node.args[1]) if len(node.args) > 1 else ""
            if key:
                self._add_config_ref(key, "env_var", default_val, node.lineno)
        elif tail in FLAG_HELPERS and node.args:
            flag_name = _expr_to_path_str(node.args[0])
            if flag_name:
                self._add_config_ref(flag_name, "feature_flag", "", node.lineno)

        self.generic_visit(node)

    def visit_Subscript(self, node: ast.Subscript) -> None:
        chain = _attr_chain(node.value)
        if chain == "os.environ" and isinstance(node.slice, ast.Constant) and isinstance(node.slice.value, str):
            self._add_config_ref(node.slice.value, "env_var", "", node.lineno)
        self.generic_visit(node)

    def _extract_http_client_call(self, node: ast.Call, tail: str, callee: str) -> None:
        callee_parts = callee.split(".")
        target_service = callee_parts[1] if callee_parts[0] == "self" and len(callee_parts) > 2 else callee_parts[0]
        method_str = ""
        raw_target = ""

        if tail in ("request", "request_json", "request_raw"):
            if len(node.args) >= 3:
                a0 = _expr_to_path_str(node.args[0])
                a1 = _expr_to_path_str(node.args[1])
                a2 = _expr_to_path_str(node.args[2])
                if a0 and a0.upper() not in VALID_HTTP_VERBS and a1.upper() in VALID_HTTP_VERBS:
                    target_service = a0.strip() or target_service
                    method_str = a1.upper()
                    raw_target = a2
                elif a0.upper() in VALID_HTTP_VERBS:
                    method_str = a0.upper()
                    raw_target = a1
            elif len(node.args) == 2:
                a0 = _expr_to_path_str(node.args[0])
                a1 = _expr_to_path_str(node.args[1])
                if a0.upper() in VALID_HTTP_VERBS:
                    method_str = a0.upper()
                    raw_target = a1
                elif a1.upper() in VALID_HTTP_VERBS:
                    target_service = a0.strip() or target_service
                    method_str = a1.upper()
                    raw_target = _expr_to_path_str(_get_kwarg(node, "path")) or _expr_to_path_str(_get_kwarg(node, "url"))
            if not raw_target:
                raw_target = _expr_to_path_str(_get_kwarg(node, "path")) or _expr_to_path_str(_get_kwarg(node, "url"))
            if not method_str:
                method_str = _expr_to_path_str(_get_kwarg(node, "method")).upper()
            svc_kw = _expr_to_path_str(_get_kwarg(node, "service")) or _expr_to_path_str(_get_kwarg(node, "service_name"))
            if svc_kw:
                target_service = svc_kw.strip()
        elif node.args:
            method_str = tail.upper()
            raw_target = _expr_to_path_str(node.args[0])
        else:
            method_str = tail.upper()
            raw_target = _expr_to_path_str(_get_kwarg(node, "url")) or _expr_to_path_str(_get_kwarg(node, "path"))

        method_str = (method_str or "").upper()
        if method_str not in VALID_HTTP_VERBS:
            return
        if not raw_target or raw_target.strip().upper() in VALID_HTTP_VERBS:
            return
        if "/" not in raw_target and "://" not in raw_target:
            return
        norm = normalize_route_path(raw_target)
        if not norm or norm == "/":
            return
        self.api_clients.append(
            {
                "file_path": self.rel_path,
                "caller_symbol": self._cur_scope(),
                "client_kind": "python_http",
                "http_method": method_str,
                "target_service": target_service,
                "raw_target": raw_target,
                "normalized_path": norm,
                "lineno": node.lineno,
            }
        )

    def _extract_event_call(self, node: ast.Call, direction: str) -> None:
        arg0 = node.args[0]
        if isinstance(arg0, ast.Name):
            self.events.append(
                {
                    "file_path": self.rel_path,
                    "symbol": self._cur_scope(),
                    "direction": direction,
                    "topic_const": arg0.id,
                    "topic_name": arg0.id,
                    "lineno": node.lineno,
                }
            )
        else:
            val = _expr_to_path_str(arg0)
            if val:
                self.events.append(
                    {
                        "file_path": self.rel_path,
                        "symbol": self._cur_scope(),
                        "direction": direction,
                        "topic_const": "",
                        "topic_name": val,
                        "lineno": node.lineno,
                    }
                )


def parse_python_file(rel_path: str, source_text: str) -> Dict[str, Any]:
    """Parse a Python file using recursive AST traversal."""
    tree = ast.parse(source_text)
    mod_doc = ast.get_docstring(tree) or ""
    purpose = mod_doc.strip().splitlines()[0] if mod_doc.strip() else ""
    visitor = _PythonVisitor(rel_path)
    visitor.visit(tree)
    return {
        "purpose": purpose,
        "symbols": visitor.symbols,
        "calls": visitor.calls,
        "dependencies": visitor.dependencies,
        "db_models": visitor.db_models,
        "api_endpoints": visitor.api_endpoints,
        "api_clients": visitor.api_clients,
        "events": visitor.events,
        "config_refs": visitor.config_refs,
    }
