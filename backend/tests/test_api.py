from fastapi.testclient import TestClient
import subprocess
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
import pytest
from sqlalchemy import select
from app.agents.graph import graph_app
from app.db.database import SessionLocal
from app.db.models import AuditLog, CheckpointSync, InboundReceipt, Inventory, PurchaseOrder, SupplierContract, WorkflowRecord
from app.main import app

client = TestClient(app)

def test_sources_expose_real_contract_region():
    response = client.get("/api/v1/sources")
    assert response.status_code == 200
    assert any(item["supplier_id"] == "SUP-BETA" and item["sku_id"] == "SKU-CHIP"
               and item["region"] == "East Asia" for item in response.json())

def test_runtime_reports_unavailable_ollama(monkeypatch):
    import requests
    from app import main
    monkeypatch.setattr(main, "USE_LLM", True)
    def offline(*args, **kwargs):
        raise requests.ConnectionError("offline")
    monkeypatch.setattr(main.requests, "get", offline)
    assert client.get("/api/v1/runtime").json()["mode"] == "unavailable"

def test_disruption_without_explicit_duration_is_rejected():
    response = client.post("/api/v1/workflows/trigger", json={
        "sku_id": "SKU-CHIP", "supplier_id": "SUP-BETA",
        "region": "East Asia", "alert_text": "Port strike with an unknown delay",
    })
    assert response.status_code == 422
    assert "unambiguous delay" in response.json()["detail"]

@pytest.fixture(autouse=True)
def restore_incoming_inventory():
    with SessionLocal() as db:
        before = db.get(Inventory, "SKU-CHIP").open_po_qty
        original_receipts = set(db.scalars(select(InboundReceipt.id)).all())
    yield
    with SessionLocal() as db:
        db.get(Inventory, "SKU-CHIP").open_po_qty = before
        for receipt in db.scalars(select(InboundReceipt)).all():
            if receipt.id not in original_receipts:
                db.delete(receipt)
        db.commit()

def test_role_required_for_approval():
    trigger = client.post("/api/v1/workflows/trigger", json={
        "sku_id": "SKU-CHIP", "supplier_id": "SUP-BETA", "scenario": "B"
    }).json()
    result = client.post(
        f"/api/v1/workflows/{trigger['thread_id']}/approve",
        json={"action": "APPROVED", "expected_revision": trigger["revision"], "notes": "test"},
        headers={"X-Role": "Analyst"},
    )
    assert result.status_code == 403

def create_draft():
    response = client.post("/api/v1/workflows/trigger", json={
        "sku_id": "SKU-CHIP", "supplier_id": "SUP-BETA", "scenario": "B"
    })
    assert response.status_code == 200
    state = response.json()
    assert state["final_status"] == "PENDING_APPROVAL"
    return state

def decide(thread_id, action, quantity=None, revision=None):
    if revision is None:
        revision = client.get(f"/api/v1/workflows/{thread_id}").json()["revision"]
    return client.post(
        f"/api/v1/workflows/{thread_id}/approve",
        json={"action": action, "quantity": quantity, "expected_revision": revision},
        headers={"X-Role": "Procurement_Manager"},
    )

def test_approval_persists_drafts_and_executes_once():
    state = create_draft()
    thread_id = state["thread_id"]
    config = {"configurable": {"thread_id": thread_id}}
    assert graph_app.get_state(config).next == ("execute_po_node",)
    check = subprocess.run(
        [sys.executable, "-c",
         "import sys; from app.agents.graph import graph_app; from app.main import get_workflow; "
         "c={'configurable':{'thread_id':sys.argv[1]}}; "
         "assert graph_app.get_state(c).next == ('execute_po_node',); "
         "assert get_workflow(sys.argv[1])['final_status'] == 'PENDING_APPROVAL'",
         thread_id],
        capture_output=True, text=True, timeout=30,
    )
    assert check.returncode == 0, check.stderr
    with SessionLocal() as db:
        before = db.get(Inventory, "SKU-CHIP").open_po_qty
        orders = db.scalars(select(PurchaseOrder).where(PurchaseOrder.thread_id == thread_id)).all()
        assert orders and all(order.status == "PENDING_APPROVAL" for order in orders)
        amount = sum(order.quantity for order in orders)
    response = decide(thread_id, "APPROVED")
    assert response.status_code == 200
    assert response.json()["final_status"] == "APPROVED"
    assert graph_app.get_state(config).next == ()
    assert decide(thread_id, "APPROVED").status_code == 409
    with SessionLocal() as db:
        assert db.get(Inventory, "SKU-CHIP").open_po_qty == before + amount
        orders = db.scalars(select(PurchaseOrder).where(PurchaseOrder.thread_id == thread_id)).all()
        assert all(order.status == "APPROVED" for order in orders)
        receipts = db.scalars(select(InboundReceipt).where(
            InboundReceipt.purchase_order_id.in_([order.id for order in orders]))).all()
        assert sum(receipt.quantity for receipt in receipts) == amount
    assert client.get(f"/api/v1/workflows/{thread_id}").json()["final_status"] == "APPROVED"

def test_modification_requires_reapproval_and_valid_quantity():
    state = create_draft()
    thread_id = state["thread_id"]
    assert decide(thread_id, "MODIFIED", -1).status_code == 422
    assert decide(thread_id, "MODIFIED", 100000).status_code == 422
    result = decide(thread_id, "MODIFIED", state["procurement_plan"]["shortage_qty"] * 1.1)
    assert result.status_code == 200
    assert result.json()["final_status"] == "PENDING_APPROVAL"
    assert result.json()["human_approval_status"] == "MODIFIED"
    rejected = decide(thread_id, "REJECTED")
    assert rejected.status_code == 200
    assert rejected.json()["procurement_plan"]["explanation"] == "Quantities modified by reviewer."
    assert decide(thread_id, "APPROVED").status_code == 409

@pytest.mark.parametrize("failure_point", ["before_update", "after_update", "after_resume"])
def test_committed_approval_recovers_after_checkpoint_failure(monkeypatch, failure_point):
    state = create_draft()
    thread_id = state["thread_id"]
    with SessionLocal() as db:
        before = db.get(Inventory, "SKU-CHIP").open_po_qty
        amount = sum(order.quantity for order in db.scalars(
            select(PurchaseOrder).where(PurchaseOrder.thread_id == thread_id)).all())
    with monkeypatch.context() as patch:
        if failure_point in {"before_update", "after_update"}:
            original = graph_app.update_state
            def fail_update(*args, **kwargs):
                if failure_point == "after_update":
                    original(*args, **kwargs)
                raise RuntimeError("simulated checkpoint interruption")
            patch.setattr(graph_app, "update_state", fail_update)
        else:
            original = graph_app.invoke
            def fail_resume(*args, **kwargs):
                original(*args, **kwargs)
                raise RuntimeError("simulated interruption after resume")
            patch.setattr(graph_app, "invoke", fail_resume)
        failing_client = TestClient(app, raise_server_exceptions=False)
        response = failing_client.post(
            f"/api/v1/workflows/{thread_id}/approve",
            json={"action": "APPROVED", "expected_revision": state["revision"]},
            headers={"X-Role": "Procurement_Manager"},
        )
        assert response.status_code == 202
        assert response.json()["checkpoint_sync"] == "PENDING"
        with SessionLocal() as db:
            assert db.get(WorkflowRecord, thread_id).status == "APPROVED"
            assert db.get(CheckpointSync, thread_id).status == "PENDING"
            assert db.get(Inventory, "SKU-CHIP").open_po_qty == before + amount
    if failure_point == "after_update":
        check = subprocess.run(
            [sys.executable, "-c",
             "import sys\nfrom fastapi.testclient import TestClient\nfrom app.main import app\n"
             "with TestClient(app) as c:\n"
             " r=c.get('/api/v1/workflows/'+sys.argv[1])\n"
             " assert r.json()['checkpoint_sync']=='SYNCED',r.text\n",
             thread_id],
            capture_output=True, text=True, timeout=30,
        )
        assert check.returncode == 0, check.stderr
    response = client.get(f"/api/v1/workflows/{thread_id}")
    assert response.json()["final_status"] == "APPROVED"
    assert response.json()["checkpoint_sync"] == "SYNCED"
    assert graph_app.get_state({"configurable": {"thread_id": thread_id}}).next == ()
    assert decide(thread_id, "APPROVED", revision=state["revision"]).status_code == 409
    with SessionLocal() as db:
        assert db.get(Inventory, "SKU-CHIP").open_po_qty == before + amount
        assert len(db.scalars(select(AuditLog).where(
            AuditLog.thread_id == thread_id, AuditLog.node == "human_approval")).all()) == 1

def test_concurrent_approvals_execute_once():
    state = create_draft()
    thread_id = state["thread_id"]
    with SessionLocal() as db:
        before = db.get(Inventory, "SKU-CHIP").open_po_qty
        amount = sum(order.quantity for order in db.scalars(
            select(PurchaseOrder).where(PurchaseOrder.thread_id == thread_id)).all())
    barrier = threading.Barrier(4)
    def submit():
        barrier.wait(timeout=10)
        return decide(thread_id, "APPROVED", revision=state["revision"]).status_code
    with ThreadPoolExecutor(max_workers=4) as executor:
        statuses = list(executor.map(lambda _: submit(), range(4)))
    assert sorted(statuses) == [200, 409, 409, 409]
    with SessionLocal() as db:
        assert db.get(Inventory, "SKU-CHIP").open_po_qty == before + amount

def test_stale_approval_cannot_approve_a_modified_draft():
    state = create_draft()
    thread_id = state["thread_id"]
    modified = decide(thread_id, "MODIFIED", state["procurement_plan"]["shortage_qty"] + 1,
                      revision=state["revision"])
    assert modified.status_code == 200
    assert modified.json()["revision"] == state["revision"] + 1
    assert decide(thread_id, "APPROVED", revision=state["revision"]).status_code == 409
    assert client.get(f"/api/v1/workflows/{thread_id}").json()["final_status"] == "PENDING_APPROVAL"
    assert decide(thread_id, "APPROVED", revision=modified.json()["revision"]).status_code == 200

def test_approval_rechecks_supplier_capacity():
    state = create_draft()
    thread_id = state["thread_id"]
    split = state["procurement_plan"]["splits"][0]
    key = (split["supplier_id"], state["procurement_plan"]["sku_id"])
    with SessionLocal() as db:
        contract = db.get(SupplierContract, key)
        previous = contract.max_capacity
        contract.max_capacity = split["qty"] - 1
        db.commit()
    try:
        assert decide(thread_id, "APPROVED", revision=state["revision"]).status_code == 409
        with SessionLocal() as db:
            assert db.get(WorkflowRecord, thread_id).status == "PENDING_APPROVAL"
            orders = db.scalars(select(PurchaseOrder).where(PurchaseOrder.thread_id == thread_id)).all()
            assert all(order.status == "PENDING_APPROVAL" for order in orders)
    finally:
        with SessionLocal() as db:
            db.get(SupplierContract, key).max_capacity = previous
            db.commit()

def test_competing_modification_and_approval_accept_only_one_revision():
    state = create_draft()
    thread_id = state["thread_id"]
    barrier = threading.Barrier(2)
    def submit(action):
        barrier.wait(timeout=10)
        quantity = state["procurement_plan"]["shortage_qty"] + 1 if action == "MODIFIED" else None
        return decide(thread_id, action, quantity, revision=state["revision"]).status_code
    with ThreadPoolExecutor(max_workers=2) as executor:
        statuses = list(executor.map(submit, ("APPROVED", "MODIFIED")))
    assert sorted(statuses) == [200, 409]
    latest = client.get(f"/api/v1/workflows/{thread_id}").json()
    assert latest["revision"] == state["revision"] + 1
    assert latest["final_status"] in {"APPROVED", "PENDING_APPROVAL"}

def test_missing_checkpoint_is_reported_as_pending(monkeypatch):
    from types import SimpleNamespace
    state = create_draft()
    thread_id = state["thread_id"]
    with monkeypatch.context() as patch:
        patch.setattr(graph_app, "get_state", lambda config: SimpleNamespace(values={}, next=()))
        response = decide(thread_id, "REJECTED", revision=state["revision"])
        assert response.status_code == 202
        assert response.json()["checkpoint_sync"] == "PENDING"
        assert client.get(f"/api/v1/workflows/{thread_id}").json()["checkpoint_sync"] == "PENDING"
    assert client.get(f"/api/v1/workflows/{thread_id}").json()["checkpoint_sync"] == "SYNCED"

def test_concurrent_recovery_resumes_only_once(monkeypatch):
    from app.agents.reconciliation import reconcile_checkpoint
    state = create_draft()
    thread_id = state["thread_id"]
    with monkeypatch.context() as patch:
        def unavailable(*args, **kwargs):
            raise RuntimeError("checkpoint unavailable")
        patch.setattr(graph_app, "update_state", unavailable)
        assert decide(thread_id, "REJECTED", revision=state["revision"]).status_code == 202
    original = graph_app.invoke
    calls = []
    def count_resume(*args, **kwargs):
        calls.append(1)
        return original(*args, **kwargs)
    monkeypatch.setattr(graph_app, "invoke", count_resume)
    barrier = threading.Barrier(4)
    def recover():
        barrier.wait(timeout=10)
        return reconcile_checkpoint(thread_id)
    with ThreadPoolExecutor(max_workers=4) as executor:
        results = list(executor.map(lambda _: recover(), range(4)))
    assert results == ["SYNCED"] * 4
    assert len(calls) == 1

def test_failure_before_decision_commit_rolls_back(monkeypatch):
    import app.main as main
    state = create_draft()
    thread_id = state["thread_id"]
    with SessionLocal() as db:
        before = db.get(Inventory, "SKU-CHIP").open_po_qty
    def fail_audit(**kwargs):
        raise RuntimeError("simulated transaction failure")
    monkeypatch.setattr(main, "AuditLog", fail_audit)
    failing_client = TestClient(app, raise_server_exceptions=False)
    response = failing_client.post(
        f"/api/v1/workflows/{thread_id}/approve",
        json={"action": "APPROVED", "expected_revision": state["revision"]},
        headers={"X-Role": "Procurement_Manager"},
    )
    assert response.status_code == 500
    with SessionLocal() as db:
        assert db.get(WorkflowRecord, thread_id).status == "PENDING_APPROVAL"
        assert db.get(WorkflowRecord, thread_id).revision == state["revision"]
        assert db.get(CheckpointSync, thread_id) is None
        assert db.get(Inventory, "SKU-CHIP").open_po_qty == before
        orders = db.scalars(select(PurchaseOrder).where(PurchaseOrder.thread_id == thread_id)).all()
        assert all(order.status == "PENDING_APPROVAL" for order in orders)

def test_background_worker_retries_checkpoint_failure(monkeypatch):
    import app.main as main
    state = create_draft()
    thread_id = state["thread_id"]
    monkeypatch.setattr(main, "RECONCILIATION_INTERVAL_SECONDS", 0.05)
    with TestClient(app) as running_client:
        with monkeypatch.context() as patch:
            def unavailable(*args, **kwargs):
                raise RuntimeError("checkpoint unavailable")
            patch.setattr(graph_app, "update_state", unavailable)
            response = running_client.post(
                f"/api/v1/workflows/{thread_id}/approve",
                json={"action": "REJECTED", "expected_revision": state["revision"]},
                headers={"X-Role": "Procurement_Manager"},
            )
            assert response.status_code == 202
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline:
            with SessionLocal() as db:
                status = db.get(CheckpointSync, thread_id).status
            if status == "SYNCED":
                break
            time.sleep(0.05)
        assert status == "SYNCED"
        assert graph_app.get_state({"configurable": {"thread_id": thread_id}}).next == ()

def test_startup_backfills_legacy_terminal_decision(monkeypatch):
    state = create_draft()
    thread_id = state["thread_id"]
    with monkeypatch.context() as patch:
        def unavailable(*args, **kwargs):
            raise RuntimeError("checkpoint unavailable")
        patch.setattr(graph_app, "update_state", unavailable)
        response = decide(thread_id, "REJECTED", revision=state["revision"])
        assert response.status_code == 202
    with SessionLocal() as db:
        db.delete(db.get(CheckpointSync, thread_id))
        db.commit()
    with TestClient(app) as running_client:
        result = running_client.get(f"/api/v1/workflows/{thread_id}")
        assert result.json()["checkpoint_sync"] == "SYNCED"
        assert result.json()["final_status"] == "REJECTED"
