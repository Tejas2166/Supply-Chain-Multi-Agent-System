import math
from datetime import date, timedelta


def project_inventory(on_hand: float, daily_demand: float, lead_days: int, safety_days: int,
                      receipts: list[tuple[date, float]], as_of: date) -> dict:
    if (not math.isfinite(on_hand) or on_hand < 0 or not math.isfinite(daily_demand)
            or daily_demand < 0 or lead_days < 0 or safety_days < 0):
        raise ValueError("Invalid inventory projection inputs")
    if any(not math.isfinite(quantity) or quantity < 0 for _, quantity in receipts):
        raise ValueError("Invalid scheduled receipt quantity")
    runway = round(on_hand / daily_demand, 2) if daily_demand > 0 else None
    available = on_hand
    worst_deficit = 0.0
    stockout = None
    by_day: dict[date, float] = {}
    for day, quantity in receipts:
        if day >= as_of:
            by_day[day] = by_day.get(day, 0.0) + quantity
    for offset in range(lead_days + safety_days):
        day = as_of + timedelta(days=offset)
        available += by_day.get(day, 0.0)
        available -= daily_demand
        if available < -1e-9 and stockout is None:
            stockout = day
        worst_deficit = max(worst_deficit, -available)
    return {
        "days_of_supply": runway,
        "projected_stockout_date": stockout,
        "shortage_qty": max(0, math.ceil(worst_deficit - 1e-9)),
    }
