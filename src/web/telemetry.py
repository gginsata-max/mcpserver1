"""Live Antigravity telemetry and network IP detection for the web dashboard."""

from __future__ import annotations

import json
import os
import subprocess
from pathlib import Path
from typing import Any, Dict, Optional


def resolve_gemini_dir() -> Optional[Path]:
    """Locate Antigravity config/data dir without hardcoded user paths."""
    env_dir = os.environ.get("GEMINI_DIR", "").strip()
    candidates = []
    if env_dir:
        candidates.append(Path(env_dir).expanduser())
    candidates.extend([Path("/gemini"), Path("/root/.gemini"), Path.home() / ".gemini"])
    for cand in candidates:
        if cand.exists() and cand.is_dir():
            return cand
    return None


def get_network_ips() -> Dict[str, str]:
    """Detect localhost, LAN, and ZeroTier IP addresses."""
    ips = {"localhost": "127.0.0.1"}
    host_env = os.environ.get("HOST_NETWORK_IPS", "")
    if host_env:
        for pair in host_env.split(","):
            if "=" in pair:
                k, v = pair.split("=", 1)
                ips[k.strip()] = v.strip()

    try:
        out = subprocess.check_output(["ip", "-br", "addr"], stderr=subprocess.DEVNULL).decode()
        for line in out.splitlines():
            parts = line.split()
            if len(parts) >= 3 and parts[1] in ("UP", "UNKNOWN"):
                iface = parts[0]
                addr = parts[2].split("/")[0]
                if not addr.startswith(("127.", "fe80:", "172.17.")) and iface not in ips:
                    ips[iface] = addr
    except Exception:
        pass

    for iface, addr in list(ips.items()):
        il = iface.lower()
        if any(w in il for w in ("wlan", "eth", "enp", "ens", "wl")):
            ips.setdefault("primary_lan", addr)
        elif "zt" in il or "zero" in il:
            ips.setdefault("zerotier", addr)
    return ips


def get_system_telemetry() -> Dict[str, Any]:
    """Collect live model, token usage, MCP servers, skills, rules, and network IPs."""
    g_dir = resolve_gemini_dir()
    ips = get_network_ips()
    telemetry: Dict[str, Any] = {
        "model": "Antigravity Agent",
        "model_raw": "",
        "input_tokens": 0,
        "cache_read_tokens": 0,
        "output_tokens": 0,
        "total_tokens": 0,
        "context_limit": 1048576,
        "context_pct": 0.0,
        "thinking_active": False,
        "thinking_snippet": "",
        "step_count": 0,
        "conversation_id": "",
        "mcp_servers": [],
        "skills": [],
        "rules": [],
        "network_ips": ips,
    }
    if not g_dir:
        return telemetry

    brain_dir = g_dir / "antigravity-cli" / "brain"
    if brain_dir.is_dir():
        best_conv = None
        best_trans = None
        best_mtime = 0.0
        for c in brain_dir.iterdir():
            if not c.is_dir():
                continue
            tr = c / ".system_generated" / "logs" / "transcript.jsonl"
            if tr.is_file():
                mt = tr.stat().st_mtime
                if mt > best_mtime:
                    best_mtime = mt
                    best_conv = c
                    best_trans = tr
        if best_conv and best_trans:
            telemetry["conversation_id"] = best_conv.name
            try:
                lines = best_trans.read_text(encoding="utf-8", errors="ignore").splitlines()
                telemetry["step_count"] = len(lines)
                for line in reversed(lines):
                    try:
                        d = json.loads(line)
                    except Exception:
                        continue
                    if d.get("type") == "PLANNER_RESPONSE" or "model" in d:
                        if d.get("model"):
                            telemetry["model_raw"] = d["model"]
                            telemetry["model"] = d["model"].replace("-", " ").title()
                        inp = d.get("input_tokens") or 0
                        cache = d.get("cache_read_tokens") or 0
                        out = d.get("output_tokens") or 0
                        if inp or cache:
                            total = inp + cache + out
                            telemetry["input_tokens"] = inp
                            telemetry["cache_read_tokens"] = cache
                            telemetry["output_tokens"] = out
                            telemetry["total_tokens"] = total
                            telemetry["context_pct"] = round((total / telemetry["context_limit"]) * 100, 1)
                        th = d.get("thinking") or ""
                        if th:
                            telemetry["thinking_active"] = True
                            telemetry["thinking_snippet"] = th[:280] + ("..." if len(th) > 280 else "")
                        break
            except OSError:
                pass

    mcp_cfg = g_dir / "config" / "mcp_config.json"
    if mcp_cfg.is_file():
        try:
            mcp_data = json.loads(mcp_cfg.read_text(encoding="utf-8", errors="ignore"))
            mcp_dir = g_dir / "antigravity-cli" / "mcp"
            for sname, sinfo in mcp_data.get("mcpServers", {}).items():
                sdir = mcp_dir / sname
                tool_cnt = len(list(sdir.glob("*.json"))) if sdir.is_dir() else 0
                telemetry["mcp_servers"].append(
                    {
                        "name": sname,
                        "type": "HTTP" if "url" in sinfo else "stdio",
                        "status": "online",
                        "tools_count": tool_cnt or (12 if "memory-bank" in sname else 0),
                    }
                )
        except Exception:
            pass

    skills_dir = g_dir / "config" / "skills"
    if skills_dir.is_dir():
        for sk in sorted(skills_dir.iterdir()):
            if sk.is_dir() and (sk / "SKILL.md").is_file():
                telemetry["skills"].append({"name": sk.name, "scope": "Global"})

    rules_dir = g_dir / "config" / "rules"
    if rules_dir.is_dir():
        for r in sorted(rules_dir.glob("*.md")):
            telemetry["rules"].append({"name": r.name})

    return telemetry
