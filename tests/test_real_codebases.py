"""Scale and multi-service benchmark tests (synthetic suite + optional external BENCHMARK_PROJECT_DIR)."""

from __future__ import annotations

import os
import sqlite3
from pathlib import Path

import pytest

from src.analysis.queries import run_impact_analysis
from src.indexer.engine import sync_project


def test_large_multi_service_synthetic_benchmark(tmp_path: Path) -> None:
    """Verify multi-service factory routes, EventBus, JS fetch, gitignore filtering, and incremental sync."""
    (tmp_path / ".gitignore").write_text("legacy_archive/\n", encoding="utf-8")
    (tmp_path / "legacy_archive" / "old_app.py").parent.mkdir(parents=True)
    (tmp_path / "legacy_archive" / "old_app.py").write_text("@app.get('/legacy')\ndef legacy(): pass\n", encoding="utf-8")

    # Shared topics
    (tmp_path / "platform_shared").mkdir()
    (tmp_path / "platform_shared" / "topics.py").write_text(
        "\n".join(f'TOPIC_EVT_{i} = "domain.event_{i}"' for i in range(12)) + "\n",
        encoding="utf-8",
    )

    # 10 services x 10 factory routes = 100 routes + pub/sub
    for s in range(10):
        svc_dir = tmp_path / "services" / f"svc_{s}"
        svc_dir.mkdir(parents=True)
        routes = "\n".join(
            f"    @app.get('/api/v1/svc{s}/items/{{item_id}}/r{r}')\n    async def handler_{s}_{r}(item_id: str):\n"
            f"        bus.publish(TOPIC_EVT_{s}, {{'id': item_id}})\n"
            for r in range(10)
        )
        (svc_dir / "app.py").write_text(
            "from fastapi import FastAPI\n"
            "from platform_shared.topics import *\n"
            f"def create_svc_{s}_app():\n"
            "    app = FastAPI()\n"
            f"{routes}"
            f"    bus.subscribe('domain.*', on_event)\n"
            "    return app\n"
            "def on_event(e): return e\n",
            encoding="utf-8",
        )

    # Frontend JS calling multiple services + tests
    js_dir = tmp_path / "frontend" / "static" / "js"
    js_dir.mkdir(parents=True)
    for s in range(5):
        (js_dir / f"svc_{s}.js").write_text(
            f"export function load{s}(id) {{ return fetch(`/api/v1/svc{s}/items/${{id}}/r0`); }}\n",
            encoding="utf-8",
        )

    tests_dir = tmp_path / "tests"
    tests_dir.mkdir()
    for s in range(5):
        (tests_dir / f"test_svc_{s}.py").write_text(
            f"from services.svc_{s}.app import create_svc_{s}_app\n"
            f"def test_r0(client):\n"
            f"    client.get('/api/v1/svc{s}/items/1/r0')\n",
            encoding="utf-8",
        )

    temp_db = tmp_path / "bench.db"
    res = sync_project(tmp_path, full=True, import_legacy=False, db_override=temp_db)
    counts = res["counts"]

    assert counts["api_endpoints"] == 100
    assert counts["api_clients"] >= 10
    assert counts["events"] >= 20
    assert counts["test_links"] >= 5

    con = sqlite3.connect(str(temp_db))
    leaked = con.execute("SELECT COUNT(*) FROM files WHERE path LIKE '%legacy_archive%'").fetchone()[0]
    con.close()
    assert leaked == 0

    res_inc = sync_project(tmp_path, full=False, import_legacy=False, db_override=temp_db)
    assert res_inc["updated_files"] == 0

    impact = run_impact_analysis(tmp_path, "services/svc_0/app.py", db_override=temp_db)
    assert impact["found"] is True
    assert "frontend/static/js/svc_0.js" in impact["affected_files"]
    assert "tests/test_svc_0.py" in impact["pytest_command"]


def test_external_benchmark_repo(tmp_path: Path) -> None:
    """Optional benchmark against a local multi-service repo provided via BENCHMARK_PROJECT_DIR."""
    target = os.environ.get("BENCHMARK_PROJECT_DIR", "").strip()
    if not target:
        pytest.skip("Set BENCHMARK_PROJECT_DIR to benchmark an external repository")

    root = Path(target).expanduser().resolve()
    if not root.is_dir():
        pytest.skip(f"BENCHMARK_PROJECT_DIR not found: {root}")

    temp_db = tmp_path / "external_bench.db"
    res = sync_project(root, full=True, import_legacy=False, db_override=temp_db)
    assert res["counts"]["files"] > 0
    assert res["counts"]["api_endpoints"] > 0
    res_inc = sync_project(root, full=False, import_legacy=False, db_override=temp_db)
    assert res_inc["updated_files"] == 0
