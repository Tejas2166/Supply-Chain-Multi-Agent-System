from datetime import date, timedelta

import pytest
from sqlalchemy import create_engine, delete, event, select, update
from sqlalchemy.orm import sessionmaker

from app.db.database import SessionLocal
from app.db.models import BillOfMaterial, Product, ProductionHistory, SKU, SupplierDeliveryHistory
from app.ml.inventory import project_inventory
from app.ml.models import InsufficientHistoryError, calculate_risk, forecast_demand

def test_seed_respects_foreign_keys(monkeypatch, tmp_path):
    from app.db import seed

    engine = create_engine(f"sqlite:///{(tmp_path / 'seed.db').as_posix()}")
    @event.listens_for(engine, "connect")
    def enable_foreign_keys(connection, _):
        connection.execute("PRAGMA foreign_keys=ON")

    session = sessionmaker(bind=engine, expire_on_commit=False)
    monkeypatch.setattr(seed, "engine", engine)
    monkeypatch.setattr(seed, "SessionLocal", session)
    try:
        seed.seed_database()
        with session() as db:
            assert len(db.scalars(select(BillOfMaterial)).all()) == 3
            assert len(db.scalars(select(ProductionHistory)).all()) == 270
    finally:
        engine.dispose()


def test_forecast_uses_bom_and_observed_production():
    with SessionLocal() as db:
        db.execute(update(ProductionHistory).where(
            ProductionHistory.product_id == "PROD-CHIP").values(quantity=10))
        assert forecast_demand(db, "SKU-CHIP") == (140.0, 300.0)
        db.execute(update(BillOfMaterial).where(
            BillOfMaterial.product_id == "PROD-CHIP").values(quantity_per_unit=2))
        assert forecast_demand(db, "SKU-CHIP") == (280.0, 600.0)
        db.rollback()

def test_forecast_combines_distinct_synthetic_product_histories():
    with SessionLocal() as db:
        db.add(SKU(id="SKU-TEST-COPPER", name="Synthetic copper", base_lead_time=4, safety_buffer=2))
        db.add_all([
            Product(id="PROD-TEST-MOTOR", name="Synthetic motor"),
            Product(id="PROD-TEST-PUMP", name="Synthetic pump"),
            BillOfMaterial(product_id="PROD-TEST-MOTOR", sku_id="SKU-TEST-COPPER", quantity_per_unit=1.5),
            BillOfMaterial(product_id="PROD-TEST-PUMP", sku_id="SKU-TEST-COPPER", quantity_per_unit=2),
        ])
        start = date(2026, 3, 1)
        db.add_all([
            ProductionHistory(product_id=product, day=start + timedelta(days=day), quantity=quantity)
            for day in range(28)
            for product, quantity in (("PROD-TEST-MOTOR", 4), ("PROD-TEST-PUMP", 6))
        ])
        assert forecast_demand(db, "SKU-TEST-COPPER") == (252.0, 540.0)
        db.rollback()


def test_models_reject_missing_training_data():
    with SessionLocal() as db:
        with pytest.raises(InsufficientHistoryError):
            forecast_demand(db, "UNKNOWN")
        db.execute(delete(SupplierDeliveryHistory))
        with pytest.raises(InsufficientHistoryError):
            calculate_risk(db, 3, 5, 0.1, 0.02)
        db.rollback()


def test_runway_uses_receipt_timing_and_intermediate_shortfalls():
    today = date(2026, 1, 1)
    on_time = project_inventory(20, 10, 3, 0, [(today + timedelta(days=2), 30)], today)
    assert on_time["shortage_qty"] == 0
    assert on_time["projected_stockout_date"] is None
    late = project_inventory(10, 10, 4, 0, [(today + timedelta(days=3), 100)], today)
    assert late["shortage_qty"] == 20
    assert late["projected_stockout_date"] == today + timedelta(days=1)


def test_zero_demand_and_overdue_receipts():
    today = date(2026, 1, 1)
    zero = project_inventory(0, 0, 3, 2, [], today)
    assert zero["days_of_supply"] is None
    assert zero["shortage_qty"] == 0
    overdue = project_inventory(0, 10, 1, 0, [(today - timedelta(days=1), 100)], today)
    assert overdue["shortage_qty"] == 10

def test_supplier_inputs_use_disruption_delay_and_historical_metrics():
    from app.optimization.suppliers import eligible_supplier_inputs
    state = {
        "trigger_event": {"sku_id": "SKU-CHIP"},
        "supplier_risks": [{"supplier_id": "SUP-BETA", "delay_days": 6,
                            "disruption_probability": 0.8}],
    }
    with SessionLocal() as db:
        suppliers = {item["supplier_id"]: item for item in eligible_supplier_inputs(db, state)}
    assert suppliers["SUP-BETA"]["lead_time"] == 16
    assert suppliers["SUP-BETA"]["risk"] == 0.8
    assert suppliers["SUP-DELTA"]["lead_time"] == 8
    assert suppliers["SUP-DELTA"]["risk"] == pytest.approx(0.09)

def test_risk_model_distinguishes_synthetic_delivery_outcomes():
    with SessionLocal() as db:
        db.execute(delete(SupplierDeliveryHistory))
        db.add_all([
            SupplierDeliveryHistory(
                supplier_id="SUP-BETA", severity=severity, delay_days=delay,
                late_rate=late, defect_rate=defect, disrupted=disrupted,
            )
            for severity, delay, late, defect, disrupted in [
                (1, 0, 0.02, 0.01, False), (5, 10, 0.30, 0.10, True),
            ] * 30
        ])
        low = calculate_risk(db, 1, 0, 0.02, 0.01)
        high = calculate_risk(db, 5, 10, 0.30, 0.10)
        assert 0 <= low < high <= 1
        assert calculate_risk(db, 5, 10, 0.30, 0.10) == high
        db.rollback()
