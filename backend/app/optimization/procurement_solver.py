import math
from ortools.linear_solver import pywraplp

def verify_allocation(splits: list[dict], suppliers: list[dict], target: float, max_days: int, *, partial: bool = False):
    eligible = {s["supplier_id"]: s for s in suppliers if s["lead_time"] <= max_days and s["risk"] < 1.0}
    seen = set()
    total = 0.0
    for split in splits:
        supplier = eligible.get(split["supplier_id"])
        quantity = split["qty"]
        if (supplier is None or split["supplier_id"] in seen or not math.isfinite(quantity)
                or split["unit_cost"] != supplier["unit_cost"] or split["lead_time"] != supplier["lead_time"]
                or quantity < supplier["moq"] - 0.01
                or quantity > supplier["max_capacity"] + 0.01
                or abs(split["line_cost"] - quantity * supplier["unit_cost"]) > 0.02):
            raise ValueError("Solver returned an invalid supplier allocation")
        seen.add(split["supplier_id"])
        total += quantity
    if (partial and total > target + 0.01) or (not partial and total < target - 0.01):
        raise ValueError("Solver returned an invalid fulfillment quantity")

def solve_procurement(shortage_qty: float, suppliers: list[dict], alpha: float, beta: float, max_days: int):
    active = [s for s in suppliers if s["lead_time"] <= max_days and s["risk"] < 1.0]
    if shortage_qty <= 0:
        return {"status": "OPTIMAL", "splits": [], "total_cost": 0.0, "risk_score": 0.0}
    solver = pywraplp.Solver.CreateSolver("SCIP")
    if not solver:
        raise RuntimeError("OR-Tools SCIP solver is unavailable")

    qty = {}
    use = {}
    for i, supplier in enumerate(active):
        qty[i] = solver.NumVar(0, supplier["max_capacity"], f"qty_{i}")
        use[i] = solver.BoolVar(f"use_{i}")
        solver.Add(qty[i] <= supplier["max_capacity"] * use[i])
        solver.Add(qty[i] >= supplier["moq"] * use[i])
    solver.Add(sum(qty[i] for i in range(len(active))) >= shortage_qty)
    objective = sum(
        qty[i] * active[i]["unit_cost"] * (alpha + beta * active[i]["risk"])
        for i in range(len(active))
    )
    solver.Minimize(objective)
    result = solver.Solve()
    if result == pywraplp.Solver.OPTIMAL:
        status = "OPTIMAL"
    elif result == pywraplp.Solver.FEASIBLE:
        status = "FEASIBLE"
    elif result == pywraplp.Solver.INFEASIBLE:
        status = "INFEASIBLE"
    else:
        status = "UNKNOWN"
    if status == "INFEASIBLE":
        partial = pywraplp.Solver.CreateSolver("SCIP")
        if not partial:
            raise RuntimeError("OR-Tools SCIP solver is unavailable")
        amounts = []
        for i, supplier in enumerate(active):
            quantity = partial.NumVar(0, supplier["max_capacity"], f"partial_{i}")
            selected = partial.BoolVar(f"partial_use_{i}")
            partial.Add(quantity <= supplier["max_capacity"] * selected)
            partial.Add(quantity >= supplier["moq"] * selected)
            amounts.append(quantity)
        partial.Add(sum(amounts) <= shortage_qty)
        partial.Maximize(sum(amounts))
        if partial.Solve() != pywraplp.Solver.OPTIMAL:
            raise RuntimeError("Partial-fulfillment optimization failed")
        partial_splits = []
        for supplier, amount in zip(active, amounts):
            quantity = amount.solution_value()
            if quantity > 0.01:
                quantity = round(quantity, 2)
                partial_splits.append({
                    "supplier_id": supplier["supplier_id"], "qty": quantity,
                    "unit_cost": supplier["unit_cost"], "lead_time": supplier["lead_time"],
                    "risk": supplier["risk"],
                    "line_cost": round(quantity * supplier["unit_cost"], 2),
                })
        verify_allocation(partial_splits, active, shortage_qty, max_days, partial=True)
        return {"status": status, "splits": [], "total_cost": 0.0, "risk_score": 0.0,
                "partial_splits": partial_splits,
                "unfilled_qty": round(shortage_qty - sum(s["qty"] for s in partial_splits), 2)}
    if status != "OPTIMAL":
        raise RuntimeError(f"Procurement optimization did not find an optimal solution: {status}")

    splits = []
    total = 0.0
    risk_score = 0.0
    for i, supplier in enumerate(active):
        amount = qty[i].solution_value()
        if amount > 0.01:
            amount = round(amount, 2)
            line_cost = round(amount * supplier["unit_cost"], 2)
            splits.append({
                "supplier_id": supplier["supplier_id"],
                "qty": amount,
                "unit_cost": supplier["unit_cost"],
                "lead_time": supplier["lead_time"],
                "risk": supplier["risk"],
                "line_cost": line_cost,
            })
            total += line_cost
            risk_score += supplier["risk"] * line_cost
    verify_allocation(splits, active, shortage_qty, max_days)
    return {
        "status": "OPTIMAL",
        "splits": splits,
        "total_cost": round(total, 2),
        "risk_score": round(risk_score / total, 3) if total else 0.0,
    }
