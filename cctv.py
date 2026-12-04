"""Live CCTV occupancy feed. Simulated by default; real cameras plug in through apply_detections()
(e.g. a YOLO/OpenCV pipeline posting the occupied spot numbers to /api/cctv/{lot_id}/detections)."""
import random
import time
from datetime import datetime, timezone

CAMERA_TIMEOUT = 30  # seconds a real detection stays authoritative before the simulator resumes


class LotFeed:
    def __init__(self, lot: dict):
        self.lot_id, self.capacity, self.profile = lot["id"], lot["capacity"], lot["profile"]
        self.occupied: set[int] = set()
        self.source = "simulated"
        self.camera_at = 0.0

    def tick(self, predictor, now: datetime | None = None, instant: bool = False) -> None:
        if time.time() - self.camera_at < CAMERA_TIMEOUT:
            return
        self.source = "simulated"
        now = now or datetime.now(timezone.utc)
        occ = predictor.occupancy(self.profile, now) + random.uniform(-0.05, 0.05)
        target = round(self.capacity * min(max(occ, 0.0), 1.0))
        diff = target - len(self.occupied)
        step = diff if instant else max(-2, min(2, diff))
        if step > 0:
            free = [s for s in range(1, self.capacity + 1) if s not in self.occupied]
            self.occupied.update(random.sample(free, min(step, len(free))))
        elif step < 0:
            self.occupied.difference_update(random.sample(sorted(self.occupied), min(-step, len(self.occupied))))

    def apply_detections(self, spots: list[int]) -> None:
        if any(s < 1 or s > self.capacity for s in spots):
            raise ValueError(f"spot numbers must be between 1 and {self.capacity}")
        self.occupied = set(spots)
        self.source = "camera"
        self.camera_at = time.time()

    def snapshot(self) -> dict:
        return {"lot_id": self.lot_id, "source": self.source, "total": self.capacity,
                "free": self.capacity - len(self.occupied), "occupied": sorted(self.occupied),
                "ts": datetime.now(timezone.utc).isoformat()}


class FeedHub:
    def __init__(self, lots: list[dict], predictor):
        self.feeds = {lot["id"]: LotFeed(lot) for lot in lots}
        for feed in self.feeds.values():
            feed.tick(predictor, instant=True)

    def get(self, lot_id: int):
        return self.feeds.get(lot_id)

    def tick_all(self, predictor) -> None:
        for feed in self.feeds.values():
            feed.tick(predictor)
