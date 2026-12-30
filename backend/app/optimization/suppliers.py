from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import Supplier, SupplierContract, SupplierMetric
from app.ml.models import InsufficientHistoryError


def eligible_supplier_inputs(db: Session, state: dict) -> list[dict]:
    trigger = state["trigger_event"]
    risks = {item["supplier_id"]: item for item in state["supplier_risks"]}
    contracts = db.scalars(select(SupplierContract).where(
        SupplierContract.sku_id == trigger["sku_id"])).all()
    suppliers = []
    for contract in contracts:
        supplier = db.get(Supplier, contract.supplier_id)
        if not supplier or not supplier.active:
            continue
        metric = db.get(SupplierMetric, contract.supplier_id)
        if not metric:
            raise InsufficientHistoryError(f"Missing supplier metrics for {contract.supplier_id}")
        risk = risks.get(contract.supplier_id)
        suppliers.append({
            "supplier_id": contract.supplier_id,
            "unit_cost": contract.unit_cost,
            "moq": contract.moq,
            "max_capacity": contract.max_capacity,
            "lead_time": contract.lead_time + (risk["delay_days"] if risk else 0),
            "risk": risk["disruption_probability"] if risk else min(1.0, metric.late_delivery_rate + metric.defect_rate),
        })
    return suppliers
