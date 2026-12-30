import math
from datetime import timedelta

import numpy as np
from sklearn.ensemble import GradientBoostingClassifier, RandomForestRegressor
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.db.models import BillOfMaterial, ProductionHistory, SupplierDeliveryHistory


class InsufficientHistoryError(ValueError):
    pass


def forecast_demand(db: Session, sku_id: str) -> tuple[float, float]:
    expected_products = db.scalar(
        select(func.count()).select_from(BillOfMaterial).where(BillOfMaterial.sku_id == sku_id)
    )
    rows = db.execute(
        select(ProductionHistory.day, func.sum(ProductionHistory.quantity * BillOfMaterial.quantity_per_unit),
               func.count(ProductionHistory.product_id))
        .join(BillOfMaterial, BillOfMaterial.product_id == ProductionHistory.product_id)
        .where(BillOfMaterial.sku_id == sku_id)
        .group_by(ProductionHistory.day)
        .order_by(ProductionHistory.day)
    ).all()
    if len(rows) < 21:
        raise InsufficientHistoryError(f"At least 21 days of BOM-linked production history are required for {sku_id}")
    if any(row[2] != expected_products for row in rows):
        raise InsufficientHistoryError(f"Production history is incomplete for {sku_id}")
    if any(rows[i].day != rows[i - 1].day + timedelta(days=1) for i in range(1, len(rows))):
        raise InsufficientHistoryError(f"Production history contains date gaps for {sku_id}")
    history = [float(row[1]) for row in rows]
    if any(not math.isfinite(value) or value < 0 for value in history):
        raise InsufficientHistoryError(f"Production history contains invalid quantities for {sku_id}")

    def features(values):
        return [float(np.mean(values[-7:])), float(np.mean(values[-14:])), values[-1]]

    x = [features(history[:i]) for i in range(14, len(history))]
    y = history[14:]
    model = RandomForestRegressor(n_estimators=40, min_samples_leaf=2, random_state=42, n_jobs=1)
    model.fit(x, y)
    predictions = []
    for _ in range(30):
        predicted = max(0.0, float(model.predict([features(history)])[0]))
        predictions.append(predicted)
        history.append(predicted)
    return round(sum(predictions[:14]), 2), round(sum(predictions), 2)


def calculate_risk(db: Session, severity: int, delay_days: int, late_rate: float, defect_rate: float) -> float:
    rows = db.scalars(select(SupplierDeliveryHistory).order_by(SupplierDeliveryHistory.id)).all()
    if len(rows) < 20 or len({row.disrupted for row in rows}) < 2:
        raise InsufficientHistoryError("At least 20 labeled supplier-delivery records with both outcomes are required")
    training = [[row.severity, row.delay_days, row.late_rate, row.defect_rate] for row in rows]
    labels = [int(row.disrupted) for row in rows]
    model = GradientBoostingClassifier(n_estimators=40, max_depth=2, min_samples_leaf=10, random_state=42)
    model.fit(training, labels)
    return round(float(model.predict_proba([[severity, delay_days, late_rate, defect_rate]])[0, 1]), 3)
