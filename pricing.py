"""Dynamic pricing: the hourly rate rises with predicted demand (occupancy) and event surges."""
from datetime import datetime, timedelta

from ml.synthetic import event_flag, to_local

MIN_MULTIPLIER = 0.8
MAX_MULTIPLIER = 1.8


def multiplier(occupancy: float, event: bool = False) -> float:
    occ = min(max(occupancy, 0.0), 1.0)
    value = MIN_MULTIPLIER + 1.0 * occ ** 2 + (0.2 if event else 0.0)
    return round(min(value, MAX_MULTIPLIER), 2)


def quote(base_rate: float, profile: str, start: datetime, hours: int, predictor) -> dict:
    slots, total = [], 0.0
    for i in range(hours):
        t = start + timedelta(hours=i)
        occ = predictor.occupancy(profile, t)
        ev = bool(event_flag(profile, to_local(t).weekday()))
        mult = multiplier(occ, ev)
        price = round(base_rate * mult, 2)
        total += price
        slots.append({"time": t.isoformat(), "predicted_occupancy": round(occ, 2), "multiplier": mult, "price": price})
    return {"hours": hours, "total": round(total, 2), "breakdown": slots}
