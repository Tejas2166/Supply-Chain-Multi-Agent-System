import random
from datetime import date, timedelta
from sqlalchemy import delete
from .database import engine, SessionLocal
from .models import (Base, Supplier, SKU, Inventory, SupplierContract, SupplierMetric, PurchaseOrder,
                     AuditLog, Product, BillOfMaterial, ProductionHistory, SupplierDeliveryHistory,
                     InboundReceipt, WorkflowRecord, CheckpointSync, TokenUsageGap)

SEED = 42

SCENARIOS = {
    "A": {
        "sku_id": "SKU-STEEL",
        "supplier_id": "SUP-ALPHA",
        "alert_text": "A routine port delay is expected for three days.",
        "region": "North",
    },
    "B": {
        "sku_id": "SKU-CHIP",
        "supplier_id": "SUP-BETA",
        "alert_text": "A port strike in East Asia may halt shipments for 12 days.",
        "region": "East Asia",
    },
    "C": {
        "sku_id": "SKU-PLASTIC",
        "supplier_id": "SUP-GAMMA",
        "alert_text": "Demand surge and factory shortage could delay raw material supply for 20 days.",
        "region": "West",
    },
}

def seed_database(reset: bool = False):
    Base.metadata.create_all(engine)
    db = SessionLocal()
    if reset:
        for model in (CheckpointSync, TokenUsageGap, AuditLog, InboundReceipt, PurchaseOrder, WorkflowRecord,
                      ProductionHistory, BillOfMaterial, Product, SupplierDeliveryHistory,
                      SupplierContract, SupplierMetric, Inventory, Supplier, SKU):
            db.execute(delete(model))
        db.commit()

    random.seed(SEED)
    if db.query(SKU).count() == 0:
        db.add_all([
            SKU(id="SKU-STEEL", name="Structural Steel", base_lead_time=7, safety_buffer=5),
            SKU(id="SKU-CHIP", name="Control Chip", base_lead_time=10, safety_buffer=7),
            SKU(id="SKU-PLASTIC", name="Industrial Plastic", base_lead_time=6, safety_buffer=4),
        ])
        db.add_all([
            Supplier(id="SUP-ALPHA", name="Alpha Metals", region="North", active=1),
            Supplier(id="SUP-BETA", name="Beta Components", region="East Asia", active=1),
            Supplier(id="SUP-GAMMA", name="Gamma Polymers", region="West", active=1),
            Supplier(id="SUP-DELTA", name="Delta Parts", region="South", active=1),
            Supplier(id="SUP-EPSILON", name="Epsilon Materials", region="East", active=1),
        ])
        db.flush()
        db.add_all([
            Inventory(sku_id="SKU-STEEL", on_hand=500, open_po_qty=100),
            Inventory(sku_id="SKU-CHIP", on_hand=80, open_po_qty=20),
            Inventory(sku_id="SKU-PLASTIC", on_hand=150, open_po_qty=0),
            SupplierMetric(supplier_id="SUP-ALPHA", late_delivery_rate=0.08, defect_rate=0.02),
            SupplierMetric(supplier_id="SUP-BETA", late_delivery_rate=0.16, defect_rate=0.04),
            SupplierMetric(supplier_id="SUP-GAMMA", late_delivery_rate=0.12, defect_rate=0.03),
            SupplierMetric(supplier_id="SUP-DELTA", late_delivery_rate=0.07, defect_rate=0.02),
            SupplierMetric(supplier_id="SUP-EPSILON", late_delivery_rate=0.10, defect_rate=0.025),
            SupplierContract(supplier_id="SUP-ALPHA", sku_id="SKU-STEEL", unit_cost=12.0, moq=50, max_capacity=600, lead_time=7),
            SupplierContract(supplier_id="SUP-DELTA", sku_id="SKU-STEEL", unit_cost=13.5, moq=40, max_capacity=400, lead_time=9),
            SupplierContract(supplier_id="SUP-BETA", sku_id="SKU-CHIP", unit_cost=18.0, moq=30, max_capacity=250, lead_time=10),
            SupplierContract(supplier_id="SUP-DELTA", sku_id="SKU-CHIP", unit_cost=20.5, moq=20, max_capacity=180, lead_time=8),
            SupplierContract(supplier_id="SUP-EPSILON", sku_id="SKU-CHIP", unit_cost=21.5, moq=20, max_capacity=200, lead_time=9),
            SupplierContract(supplier_id="SUP-GAMMA", sku_id="SKU-PLASTIC", unit_cost=8.0, moq=100, max_capacity=400, lead_time=6),
            SupplierContract(supplier_id="SUP-EPSILON", sku_id="SKU-PLASTIC", unit_cost=9.2, moq=80, max_capacity=260, lead_time=8),
        ])
        products = [
            ("PROD-STEEL", "Steel assembly", "SKU-STEEL", 24.0),
            ("PROD-CHIP", "Control unit", "SKU-CHIP", 13.0),
            ("PROD-PLASTIC", "Plastic assembly", "SKU-PLASTIC", 75.0),
        ]
        rng = random.Random(SEED)
        db.add_all(Product(id=product_id, name=name) for product_id, name, _, _ in products)
        db.flush()
        for product_id, name, sku_id, daily in products:
            db.add(BillOfMaterial(product_id=product_id, sku_id=sku_id, quantity_per_unit=1.0))
            for offset in range(90):
                db.add(ProductionHistory(product_id=product_id, day=date(2025, 1, 1) + timedelta(days=offset),
                                         quantity=round(max(0.0, rng.gauss(daily, daily * 0.06)), 2)))
        metrics = [
            ("SUP-ALPHA", 0.08, 0.02), ("SUP-BETA", 0.16, 0.04),
            ("SUP-GAMMA", 0.12, 0.03), ("SUP-DELTA", 0.07, 0.02),
            ("SUP-EPSILON", 0.10, 0.025),
        ]
        for supplier_id, late_rate, defect_rate in metrics:
            for _ in range(80):
                severity = rng.randint(1, 5)
                delay = rng.choice((0, 1, 3, 5, 8, 12, 20))
                probability = min(0.95, 0.05 + severity * 0.14 + delay * 0.012 + late_rate * 0.3)
                db.add(SupplierDeliveryHistory(supplier_id=supplier_id, severity=severity, delay_days=delay,
                                               late_rate=late_rate, defect_rate=defect_rate,
                                               disrupted=rng.random() < probability))
        db.commit()
    db.close()
