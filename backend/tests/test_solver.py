import pytest
from app.optimization.procurement_solver import solve_procurement, verify_allocation

def test_feasible_split_and_moq():
    suppliers = [
        {"supplier_id": "A", "unit_cost": 10, "moq": 20, "max_capacity": 100, "lead_time": 5, "risk": 0.2},
        {"supplier_id": "B", "unit_cost": 12, "moq": 20, "max_capacity": 100, "lead_time": 7, "risk": 0.1},
    ]
    result = solve_procurement(80, suppliers, 0.7, 0.3, 21)
    assert result["status"] == "OPTIMAL"
    assert sum(split["qty"] for split in result["splits"]) >= 80 - 0.01

def test_infeasible_capacity():
    suppliers = [
        {"supplier_id": "A", "unit_cost": 10, "moq": 20, "max_capacity": 30, "lead_time": 5, "risk": 0.2},
    ]
    result = solve_procurement(100, suppliers, 0.7, 0.3, 21)
    assert result["status"] == "INFEASIBLE"
    assert result["partial_splits"][0]["qty"] == 30
    assert result["unfilled_qty"] == 70

def test_verifier_rejects_allocation_above_capacity():
    suppliers = [
        {"supplier_id": "A", "unit_cost": 10, "moq": 20, "max_capacity": 30, "lead_time": 5, "risk": 0.2},
    ]
    with pytest.raises(ValueError):
        verify_allocation([{"supplier_id": "A", "qty": 40, "line_cost": 400,
                            "unit_cost": 10, "lead_time": 5}], suppliers, 40, 21)
