"""Core tests: model, pricing, ledger, booking flow. Run: pytest"""
import importlib
from datetime import datetime, timedelta, timezone

import pytest

from backend import db, ledger, pricing
from backend.cctv import LotFeed
from backend.prediction import Predictor
from ml.train import train


@pytest.fixture(scope="module")
def predictor():
    model, metrics = train(weeks=6, save=False)
    assert metrics["r2"] > 0.8
    return Predictor(model)


@pytest.fixture
def tmp_env(tmp_path, monkeypatch):
    monkeypatch.setenv("ZENPARK_DB", str(tmp_path / "test.db"))
    monkeypatch.setenv("ZENPARK_MODEL", str(tmp_path / "model.joblib"))
    monkeypatch.setenv("ZENPARK_TZ_OFFSET_MINUTES", "0")
    db.init_db()


def utc(y, m, d, h):
    return datetime(y, m, d, h, tzinfo=timezone.utc)


def test_prediction_matches_demand_pattern(predictor, monkeypatch):
    monkeypatch.setenv("ZENPARK_TZ_OFFSET_MINUTES", "0")
    monday_noon, sunday_3am = utc(2026, 12, 7, 12), utc(2026, 12, 6, 3)
    assert predictor.occupancy("office", monday_noon) > 0.7
    assert predictor.occupancy("office", sunday_3am) < 0.2
    assert predictor.occupancy("mall", utc(2026, 12, 5, 16)) > predictor.occupancy("mall", utc(2026, 12, 7, 16))


def test_price_rises_with_demand_and_is_bounded():
    values = [pricing.multiplier(o) for o in (0.0, 0.3, 0.6, 0.9, 1.0)]
    assert values == sorted(values)
    assert min(values) >= pricing.MIN_MULTIPLIER and pricing.multiplier(1.0, event=True) <= pricing.MAX_MULTIPLIER


def test_quote_total_equals_sum_of_slots(predictor):
    q = pricing.quote(40.0, "office", utc(2026, 12, 7, 9), 3, predictor)
    assert len(q["breakdown"]) == 3 and q["total"] == round(sum(s["price"] for s in q["breakdown"]), 2)


def test_ledger_detects_tampering(tmp_env):
    with db.connect() as conn, db.tx(conn):
        ledger.append(conn, "BOOKING", {"amount": 100})
        ledger.append(conn, "BOOKING", {"amount": 50})
    with db.connect() as conn:
        assert ledger.verify(conn) == {"valid": True, "blocks": 3, "broken_at": None}
        conn.execute("UPDATE ledger SET payload='{\"amount\":1}' WHERE idx=1")
        assert ledger.verify(conn)["valid"] is False


def test_camera_detections_override_simulation(predictor):
    feed = LotFeed({"id": 1, "capacity": 10, "profile": "office"})
    feed.apply_detections([1, 2, 3])
    feed.tick(predictor)  # ignored while the camera data is fresh
    snap = feed.snapshot()
    assert snap["occupied"] == [1, 2, 3] and snap["source"] == "camera" and snap["free"] == 7
    with pytest.raises(ValueError):
        feed.apply_detections([11])


def test_booking_flow_with_conflicts_and_cancel(tmp_env, predictor):
    from fastapi.testclient import TestClient

    import backend.main as main
    importlib.reload(main)
    main.startup()
    with db.connect() as conn:  # tiny lot so capacity conflicts are easy to test
        conn.execute("INSERT INTO lots(id,name,profile,capacity,base_rate,owner) VALUES (99,'Tiny','office',1,40,'Node Alpha')")
    main.S.hub = main.FeedHub(db.list_lots(), main.S.predictor)
    client = TestClient(main.app)
    start = (datetime.now(timezone.utc) + timedelta(hours=3)).isoformat()

    first = client.post("/api/bookings", json={"lot_id": 99, "user": "asha", "start": start, "hours": 2})
    assert first.status_code == 201 and first.json()["spot"] == 1
    assert client.post("/api/bookings", json={"lot_id": 99, "user": "ravi", "start": start, "hours": 1}).status_code == 409
    assert client.post("/api/bookings", json={"lot_id": 99, "user": "x", "start": "2020-01-01T00:00:00Z", "hours": 1}).status_code == 400

    bid = first.json()["booking_id"]
    assert client.delete(f"/api/bookings/{bid}?user=ravi").status_code == 403
    cancelled = client.delete(f"/api/bookings/{bid}?user=asha").json()
    assert cancelled["refund"] == first.json()["price"]
    assert client.post("/api/bookings", json={"lot_id": 99, "user": "ravi", "start": start, "hours": 1}).status_code == 201
    assert client.get("/api/network/verify").json()["valid"] is True
