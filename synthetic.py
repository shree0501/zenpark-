"""Synthetic parking-demand patterns used to train the model and to drive the simulated CCTV feed."""
import math
import os
from datetime import datetime, timedelta, timezone

import numpy as np

PROFILES = ["office", "mall", "station", "stadium"]


def to_local(dt: datetime) -> datetime:
    """Server works in UTC; demand patterns follow local time (default IST, UTC+5:30)."""
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    offset = timedelta(minutes=int(os.getenv("ZENPARK_TZ_OFFSET_MINUTES", "330")))
    return dt.astimezone(timezone.utc) + offset


def _bump(hour: float, centre: float, width: float) -> float:
    return math.exp(-0.5 * ((hour - centre) / width) ** 2)


def event_flag(profile: str, dow: int) -> int:
    """Stadium hosts events on Wednesday and Saturday (stand-in for a real event calendar)."""
    return int(profile == "stadium" and dow in (2, 5))


def base_pattern(profile: str, hour: int, dow: int, event: int) -> float:
    weekend = dow >= 5
    if profile == "office":
        occ = 0.08 + (0.12 * _bump(hour, 13, 4) if weekend else 0.85 * _bump(hour, 12.5, 3.0))
    elif profile == "mall":
        occ = 0.10 + 0.85 * _bump(hour, 16, 3.5) if weekend else 0.08 + 0.55 * _bump(hour, 18.5, 2.5)
    elif profile == "station":
        if weekend:
            occ = 0.20 + 0.35 * _bump(hour, 12, 4)
        else:
            occ = 0.12 + 0.75 * _bump(hour, 8.5, 1.5) + 0.70 * _bump(hour, 18.5, 1.8)
    else:  # stadium
        occ = 0.10 + (0.85 * _bump(hour, 20, 2.2) if event else 0.05 * _bump(hour, 18, 3))
    return float(min(max(occ, 0.0), 0.98))


def features(profile: str, dt: datetime) -> list[int]:
    local = to_local(dt)
    dow = local.weekday()
    return [local.hour, dow, int(dow >= 5), PROFILES.index(profile), event_flag(profile, dow)]


def make_dataset(weeks: int = 12, seed: int = 0):
    rng = np.random.default_rng(seed)
    X, y = [], []
    for profile in PROFILES:
        for dow in range(7):
            for hour in range(24):
                ev = event_flag(profile, dow)
                for _ in range(weeks):
                    occ = base_pattern(profile, hour, dow, ev) + rng.normal(0, 0.04)
                    X.append([hour, dow, int(dow >= 5), PROFILES.index(profile), ev])
                    y.append(min(max(occ, 0.0), 1.0))
    return np.array(X), np.array(y)
