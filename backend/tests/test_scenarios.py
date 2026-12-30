from fastapi.testclient import TestClient
from app.main import app

client = TestClient(app)

def test_scenario_a_buffer_absorbed():
    result = client.post("/api/v1/workflows/trigger", json={
        "sku_id": "SKU-STEEL", "supplier_id": "SUP-ALPHA", "scenario": "A"
    })
    assert result.status_code == 200
    state = result.json()
    assert state["final_status"] == "BUFFER_ABSORBED"
    assert state["inventory_impact"]["shortage_qty"] == 0
    assert state["token_metrics"]["prompt_tokens"] + state["token_metrics"]["completion_tokens"] < 120

def test_scenario_b_pending_approval():
    result = client.post("/api/v1/workflows/trigger", json={
        "sku_id": "SKU-CHIP", "supplier_id": "SUP-BETA", "scenario": "B"
    })
    state = result.json()
    assert state["final_status"] == "PENDING_APPROVAL"
    assert len(state["procurement_plan"]["splits"]) == 2
    assert state["token_metrics"]["prompt_tokens"] + state["token_metrics"]["completion_tokens"] < 300

def test_scenario_c_infeasible_or_partial():
    result = client.post("/api/v1/workflows/trigger", json={
        "sku_id": "SKU-PLASTIC", "supplier_id": "SUP-GAMMA", "scenario": "C"
    })
    state = result.json()
    assert state["final_status"] == "INFEASIBLE"
    assert state["procurement_plan"]["solver_status"] == "INFEASIBLE"
    assert state["procurement_plan"]["partial_splits"]
    assert state["procurement_plan"]["unfilled_qty"] > 0
