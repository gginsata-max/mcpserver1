"""Tests for single-file memory_bank.db, WAL/FTS5, read-only guard, and non-destructive legacy import."""

from __future__ import annotations

import sqlite3
from pathlib import Path

from src.db.connection import db_exists, get_db_path, open_db
from src.db.workspace import discover_projects
from src.memory.exporter import render_markdown_report
from src.memory.legacy_import import import_legacy_memory_bank
from src.memory.store import get_project_summary, query_memory, record_decision, record_error, record_feature_flag, record_progress


def test_readonly_summary_does_not_create_db(tmp_path: Path) -> None:
    proj = tmp_path / "clean_proj"
    proj.mkdir()
    summary = get_project_summary(proj)
    assert summary["initialized"] is False
    assert not db_exists(proj)
    assert not (proj / "memory-bank").exists()


def test_wal_fts5_and_git_exclude(tmp_path: Path) -> None:
    proj = tmp_path / "git_proj"
    (proj / ".git" / "info").mkdir(parents=True)
    record_decision(proj, "Use WAL mode", "Enable WAL for concurrent readers", "Prevents locking", ["src/app.py"])
    record_error(proj, "Timeout bug", "DB locked", "Missing busy_timeout", "Added PRAGMA busy_timeout=5000", ["src/app.py"])
    record_progress(proj, last_done="Setup DB", next_step="Build API", stage="Phase 1", group_name="Core", status="Done")
    record_feature_flag(proj, "new_ui", status="Açık", enabled_for="admin", description="Enable V3 UI")

    assert db_exists(proj)
    exclude = (proj / ".git" / "info" / "exclude").read_text(encoding="utf-8")
    assert "memory_bank.db" in exclude

    with open_db(proj, readonly=True) as conn:
        mode = conn.execute("PRAGMA journal_mode").fetchone()[0]
        assert mode.lower() == "wal"
        ver = conn.execute("SELECT value FROM meta WHERE key = 'schema_version'").fetchone()[0]
        assert ver == "3"

    mem = query_memory(proj, file_path="src/app.py")
    assert len(mem["decisions"]) == 1
    assert len(mem["errors"]) == 1
    assert len(mem["flags"]) == 1

    md = render_markdown_report(proj)
    assert "Use WAL mode" in md
    assert "Timeout bug" in md
    assert not (proj / "MEMORY_REPORT.md").exists()


def test_non_destructive_legacy_import(tmp_path: Path) -> None:
    proj = tmp_path / "legacy_proj"
    mb = proj / "memory-bank"
    mb.mkdir(parents=True)
    (mb / "ilerleme.md").write_text("- **Aşama:** Beta\n- **Son Yapılan İş:** Auth\n- **Sıradaki İş:** Billing\n", encoding="utf-8")
    (mb / "karar-gunlugu.md").write_text("### [2026-11-20] Switch to FastAPI\nAffected: `app/main.py`\n", encoding="utf-8")
    (mb / "hata-gunlugu.md").write_text("### 2026-11-21 - Fix CORS\nIn `app/gateway.py`\n", encoding="utf-8")

    # Legacy code_index.sqlite with a task
    leg_db = mb / "code_index.sqlite"
    con = sqlite3.connect(str(leg_db))
    con.execute(
        """CREATE TABLE tasks (
            id TEXT PRIMARY KEY, project TEXT, title TEXT, description TEXT, status TEXT,
            requires_approval INTEGER, analysis_done INTEGER, progress INTEGER, depends_on TEXT,
            created_by TEXT, updated_by TEXT, notes TEXT, created_at TEXT, updated_at TEXT
        )"""
    )
    con.execute(
        "INSERT INTO tasks VALUES ('t1','i18n','Translate','desc','proposed',1,0,0,'','planner','','','2026-11-20','2026-11-20')"
    )
    con.commit()
    con.close()

    res = import_legacy_memory_bank(proj)
    assert res["imported"] is True
    assert res["decisions"] == 1
    assert res["errors"] == 1
    assert res["sqlite_rows"] == 1
    # Legacy files remain untouched
    assert (mb / "ilerleme.md").is_file()
    assert leg_db.is_file()

    # Second run is idempotent
    res2 = import_legacy_memory_bank(proj)
    assert res2["imported"] is False


def test_workspace_discovery_skips_skills_and_gitignored(tmp_path: Path) -> None:
    (tmp_path / ".gitignore").write_text("archived/\n", encoding="utf-8")
    (tmp_path / "skills" / "memory-bank").mkdir(parents=True)
    (tmp_path / "skills" / "memory-bank" / "SKILL.md").write_text("skill", encoding="utf-8")
    (tmp_path / "archived" / "old_proj" / ".git").mkdir(parents=True)

    real_proj = tmp_path / "group" / "real_app"
    (real_proj / ".git").mkdir(parents=True)
    (real_proj / "ignored_sub" / "nested_proj" / ".git").mkdir(parents=True)
    (real_proj / ".gitignore").write_text("ignored_sub/\n", encoding="utf-8")

    found = discover_projects(tmp_path)
    names = [p["name"] for p in found]
    assert "real_app" in names
    assert "memory-bank" not in names
    assert "old_proj" not in names
    assert "nested_proj" not in names
