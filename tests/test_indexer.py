"""Tests for 6-layer incremental Python/JS/HTML indexer, EventBus, HTTP clients, and test links."""

from __future__ import annotations

from pathlib import Path

from src.analysis.queries import get_architecture_map, get_dependency_graph, get_file_brief, run_code_search, run_impact_analysis
from src.indexer.engine import sync_project
from src.indexer.linker import topic_matches


def _create_sample_microservice_repo(root: Path) -> None:
    (root / ".gitignore").write_text("legacy_dump/\n", encoding="utf-8")
    (root / ".env").write_text("API_SECRET_KEY=super_secret_123\nAPP_PORT=8100\n", encoding="utf-8")

    # Gitignored folder that must never be indexed
    (root / "legacy_dump").mkdir(parents=True)
    (root / "legacy_dump" / "old.py").write_text("def old_fn(): pass\n", encoding="utf-8")

    # Shared events & models
    (root / "services" / "shared").mkdir(parents=True)
    (root / "services" / "shared" / "topics.py").write_text(
        'TOPIC_ORDER_CREATED = "order.created"\n', encoding="utf-8"
    )
    (root / "services" / "orders").mkdir(parents=True)
    (root / "services" / "orders" / "models.py").write_text(
        "from sqlalchemy import Column, Integer, ForeignKey\n"
        "class Order:\n"
        "    __tablename__ = 'orders'\n"
        "    id = Column(Integer)\n"
        "    user_id = Column(Integer, ForeignKey('users.id'))\n",
        encoding="utf-8",
    )
    (root / "services" / "orders" / "app.py").write_text(
        "from fastapi import FastAPI\n"
        "from services.shared.topics import TOPIC_ORDER_CREATED\n"
        "def create_orders_app():\n"
        "    app = FastAPI()\n"
        "    @app.post('/api/v1/orders/{order_id}/confirm')\n"
        "    async def confirm_order(order_id: str):\n"
        "        bus.publish(TOPIC_ORDER_CREATED, {'id': order_id})\n"
        "        return {'ok': True}\n"
        "    return app\n",
        encoding="utf-8",
    )

    # Notification subscriber with wildcard
    (root / "services" / "notify").mkdir(parents=True)
    (root / "services" / "notify" / "worker.py").write_text(
        "def setup(bus):\n"
        "    bus.subscribe('order.#', on_order)\n"
        "def on_order(ev):\n"
        "    return ev\n",
        encoding="utf-8",
    )

    # Frontend JS calling normalized route + feature flag
    (root / "services" / "gateway" / "static" / "js").mkdir(parents=True)
    (root / "services" / "gateway" / "static" / "js" / "checkout.js").write_text(
        "async function confirmOrder(id) {\n"
        "  if (isFeatureEnabled('fast_checkout')) {\n"
        "    return fetch(`/api/v1/orders/${id}/confirm`, { method: 'POST' });\n"
        "  }\n"
        "}\n",
        encoding="utf-8",
    )

    # Test linked by import & API call
    (root / "tests").mkdir(parents=True)
    (root / "tests" / "test_orders.py").write_text(
        "from services.orders.app import create_orders_app\n"
        "def test_confirm(client):\n"
        "    client.post('/api/v1/orders/123/confirm')\n",
        encoding="utf-8",
    )


def test_6_layer_indexing_and_incremental_sync(tmp_path: Path) -> None:
    _create_sample_microservice_repo(tmp_path)
    res1 = sync_project(tmp_path)
    assert res1["updated_files"] == 6
    assert res1["counts"]["api_endpoints"] == 1
    assert res1["counts"]["db_models"] == 1
    assert res1["counts"]["api_clients"] >= 2  # js fetch + test client
    assert res1["counts"]["events"] >= 3  # define + publish + subscribe
    assert res1["counts"]["test_links"] >= 1

    # Secret masking in .env
    flags = get_architecture_map(tmp_path, scope="flags")["items"]
    sec = [f for f in flags if f["key_name"] == "API_SECRET_KEY"][0]
    assert sec["default_value"] == "********"
    assert sec["is_secret"] == 1

    # Incremental re-run skips unchanged files
    res2 = sync_project(tmp_path)
    assert res2["updated_files"] == 0
    assert res2["skipped_files"] == 6

    # Factory route + frontend caller + EventBus peer + test link in impact_analysis
    impact = run_impact_analysis(tmp_path, "services/orders/app.py")
    assert "services/gateway/static/js/checkout.js" in impact["affected_files"]
    assert "services/notify/worker.py" in impact["affected_files"]
    assert "tests/test_orders.py" in impact["pytest_command"]

    # File brief and FTS5 search
    brief = get_file_brief(tmp_path, "services/orders/app.py")
    assert brief["found"] is True
    assert len(brief["endpoints"]) == 1
    assert len(brief["incoming_route_callers"]) >= 1

    hits = run_code_search(tmp_path, "confirm_order")
    assert any("services/orders/app.py" in h["file_path"] for h in hits)

    graph = get_dependency_graph(tmp_path)
    edge_types = {e["type"] for e in graph["edges"]}
    assert "frontend_api" in edge_types
    assert "event" in edge_types


def test_topic_wildcard_matching() -> None:
    assert topic_matches("tenant.#", "tenant.created") is True
    assert topic_matches("order.*", "order.created") is True
    assert topic_matches("order.*", "order.item.created") is False


def test_three_arg_service_http_wrapper_parsing(tmp_path: Path) -> None:
    (tmp_path / "services" / "gateway").mkdir(parents=True)
    (tmp_path / "services" / "gateway" / "app.py").write_text(
        "class Gw:\n"
        "    def call(self, svc_clients, tid):\n"
        "        self.http_client.request('tenant', 'GET', f'/api/v1/tenants/{tid}')\n"
        "        svc_clients.request_json('billing', 'POST', '/api/v1/invoices')\n",
        encoding="utf-8",
    )
    res = sync_project(tmp_path)
    assert res["counts"]["api_clients"] == 2
    clients = get_architecture_map(tmp_path, scope="clients")["items"]
    assert all(c["http_method"] in {"GET", "POST"} for c in clients)
    assert all(c["normalized_path"] != "/GET" for c in clients)
    by_svc = {c["target_service"]: c for c in clients}
    assert by_svc["tenant"]["http_method"] == "GET"
    assert by_svc["tenant"]["normalized_path"] == "/api/v1/tenants/{*}"
    assert by_svc["billing"]["http_method"] == "POST"
    assert by_svc["billing"]["normalized_path"] == "/api/v1/invoices"


def test_impact_analysis_does_not_leak_across_same_stem_modules(tmp_path: Path) -> None:
    (tmp_path / "services" / "alpha_service").mkdir(parents=True)
    (tmp_path / "services" / "beta_service").mkdir(parents=True)
    (tmp_path / "services" / "alpha_service" / "service.py").write_text("def run_alpha(): return 1\n", encoding="utf-8")
    (tmp_path / "services" / "alpha_service" / "app.py").write_text(
        "from services.alpha_service.service import run_alpha\n", encoding="utf-8"
    )
    (tmp_path / "services" / "beta_service" / "service.py").write_text("def run_beta(): return 2\n", encoding="utf-8")
    (tmp_path / "services" / "beta_service" / "app.py").write_text(
        "from services.beta_service.service import run_beta\n", encoding="utf-8"
    )
    sync_project(tmp_path)
    impact = run_impact_analysis(tmp_path, "services/alpha_service/service.py")
    assert "services/alpha_service/app.py" in impact["affected_files"]
    assert "services/beta_service/app.py" not in impact["affected_files"]
