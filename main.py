"""ZenPark API.  Run:  uvicorn backend.main:app --reload   then open http://localhost:8000"""
import asyncio
import json
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path

from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import StreamingResponse
from fastapi.staticfiles import StaticFiles

from backend import db, ledger, pricing
from backend.cctv import FeedHub
from backend.models import BookingRequest, DetectionsRequest
from backend.prediction import load_predictor
from ml.synthetic import event_flag, to_local


class State:
    predictor = None
    hub = None


S = State()


def startup() -> None:
    db.init_db()
    S.predictor = load_predictor()
    S.hub = FeedHub(db.list_lots(), S.predictor)


async def _ticker():
    while True:
        S.hub.tick_all(S.predictor)
        await asyncio.sleep(1.5)


@asynccontextmanager
async def lifespan(_: FastAPI):
    startup()
    task = asyncio.create_task(_ticker())
    yield
    task.cancel()


app = FastAPI(title="ZenPark", version="1.0.0", lifespan=lifespan)


# ---------- helpers ----------
def iso(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def parse_time(value: str) -> datetime:
    try:
        dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        raise HTTPException(400, "Invalid datetime, use ISO 8601 (e.g. 2026-12-05T10:00:00Z)")
    return (dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)).astimezone(timezone.utc)


def lot_or_404(lot_id: int) -> dict:
    lot = db.get_lot(lot_id)
    if not lot:
        raise HTTPException(404, f"Lot {lot_id} not found")
    return lot


def reserved_now(lot_id: int) -> list[int]:
    now = iso(datetime.now(timezone.utc))
    with db.connect() as conn:
        rows = conn.execute("SELECT spot FROM bookings WHERE lot_id=? AND status='CONFIRMED' AND start<=? AND end>?",
                            (lot_id, now, now)).fetchall()
    return sorted(r["spot"] for r in rows)


# ---------- lots, prediction, pricing ----------
@app.get("/api/lots")
def lots():
    now, out = datetime.now(timezone.utc), []
    for lot in db.list_lots():
        snap = S.hub.get(lot["id"]).snapshot()
        occ = 1 - snap["free"] / lot["capacity"]
        ev = bool(event_flag(lot["profile"], to_local(now).weekday()))
        out.append({**lot, "free_now": snap["free"], "occupancy": round(occ, 2), "feed_source": snap["source"],
                    "price_per_hour": round(lot["base_rate"] * pricing.multiplier(occ, ev), 2)})
    return out


@app.get("/api/lots/{lot_id}/predict")
def predict(lot_id: int, hours: int = Query(12, ge=1, le=48)):
    lot = lot_or_404(lot_id)
    start = datetime.now(timezone.utc).replace(minute=0, second=0, microsecond=0)
    rows = []
    for i in range(hours):
        t = start + timedelta(hours=i)
        occ = S.predictor.occupancy(lot["profile"], t)
        rows.append({"time": iso(t), "local_hour": to_local(t).hour, "occupancy": round(occ, 2),
                     "predicted_free": round(lot["capacity"] * (1 - occ))})
    return {"lot_id": lot_id, "forecast": rows, "quietest": min(rows, key=lambda r: r["occupancy"])}


@app.get("/api/lots/{lot_id}/quote")
def quote(lot_id: int, start: str, hours: int = Query(1, ge=1, le=24)):
    lot = lot_or_404(lot_id)
    return pricing.quote(lot["base_rate"], lot["profile"], parse_time(start), hours, S.predictor)


# ---------- bookings ----------
@app.post("/api/bookings", status_code=201)
def create_booking(req: BookingRequest):
    start = parse_time(req.start)
    now = datetime.now(timezone.utc)
    if start < now - timedelta(minutes=5):
        raise HTTPException(400, "Start time is in the past")
    if start > now + timedelta(days=7):
        raise HTTPException(400, "Pre-booking is limited to 7 days ahead")
    end = start + timedelta(hours=req.hours)
    lot = lot_or_404(req.lot_id)
    price = pricing.quote(lot["base_rate"], lot["profile"], start, req.hours, S.predictor)["total"]

    with db.connect() as conn, db.tx(conn):
        taken = {r["spot"] for r in conn.execute(
            "SELECT spot FROM bookings WHERE lot_id=? AND status='CONFIRMED' AND start<? AND end>?",
            (lot["id"], iso(end), iso(start)))}
        spot = next((s for s in range(1, lot["capacity"] + 1) if s not in taken), None)
        if spot is None:
            raise HTTPException(409, "No spots available for that time window")
        cur = conn.execute("INSERT INTO bookings(lot_id,spot,user,start,end,price,created) VALUES (?,?,?,?,?,?,?)",
                           (lot["id"], spot, req.user, iso(start), iso(end), price, iso(now)))
        booking_id = cur.lastrowid
        fee = round(price * ledger.NETWORK_FEE, 2)
        ledger.append(conn, "BOOKING", {"booking_id": booking_id, "lot_id": lot["id"], "owner": lot["owner"],
                                        "user": req.user, "amount": price, "owner_share": round(price - fee, 2),
                                        "network_fee": fee})
    return {"booking_id": booking_id, "lot": lot["name"], "spot": spot, "start": iso(start), "end": iso(end),
            "price": price, "status": "CONFIRMED"}


@app.get("/api/bookings")
def my_bookings(user: str):
    with db.connect() as conn:
        rows = conn.execute("SELECT b.*, l.name AS lot FROM bookings b JOIN lots l ON l.id=b.lot_id "
                            "WHERE b.user=? ORDER BY b.start DESC LIMIT 50", (user,)).fetchall()
    return [dict(r) for r in rows]


@app.delete("/api/bookings/{booking_id}")
def cancel_booking(booking_id: int, user: str):
    now = datetime.now(timezone.utc)
    with db.connect() as conn, db.tx(conn):
        b = conn.execute("SELECT b.*, l.owner FROM bookings b JOIN lots l ON l.id=b.lot_id WHERE b.id=?",
                         (booking_id,)).fetchone()
        if not b:
            raise HTTPException(404, "Booking not found")
        if b["user"] != user:
            raise HTTPException(403, "Not your booking")
        if b["status"] != "CONFIRMED":
            raise HTTPException(409, "Booking already cancelled")
        refund = b["price"] if parse_time(b["start"]) - now >= timedelta(hours=1) else 0.0  # full refund >= 1h ahead
        conn.execute("UPDATE bookings SET status='CANCELLED', refund=? WHERE id=?", (refund, booking_id))
        ledger.append(conn, "CANCEL", {"booking_id": booking_id, "owner": b["owner"], "user": user, "refund": refund})
    return {"booking_id": booking_id, "status": "CANCELLED", "refund": refund}


# ---------- decentralized network ----------
@app.get("/api/network/chain")
def chain(limit: int = Query(10, ge=1, le=100)):
    with db.connect() as conn:
        return ledger.recent(conn, limit)


@app.get("/api/network/verify")
def verify():
    with db.connect() as conn:
        return ledger.verify(conn)


@app.get("/api/network/owners")
def owners():
    with db.connect() as conn:
        rows = conn.execute("SELECT l.owner AS owner, COUNT(DISTINCT l.id) AS lots, COUNT(b.id) AS bookings, "
                            "COALESCE(SUM(b.price),0) AS gross FROM lots l "
                            "LEFT JOIN bookings b ON b.lot_id=l.id AND b.status='CONFIRMED' GROUP BY l.owner").fetchall()
    return [{**dict(r), "earnings": round(r["gross"] * (1 - ledger.NETWORK_FEE), 2)} for r in rows]


# ---------- CCTV ----------
def _frame(lot_id: int) -> dict:
    feed = S.hub.get(lot_id)
    if not feed:
        raise HTTPException(404, f"Lot {lot_id} not found")
    return {**feed.snapshot(), "reserved": reserved_now(lot_id)}


@app.get("/api/cctv/{lot_id}/snapshot")
def cctv_snapshot(lot_id: int):
    return _frame(lot_id)


@app.get("/api/cctv/{lot_id}/stream")
async def cctv_stream(lot_id: int):
    _frame(lot_id)  # 404 early

    async def events():
        while True:
            yield f"data: {json.dumps(_frame(lot_id))}\n\n"
            await asyncio.sleep(1)

    return StreamingResponse(events(), media_type="text/event-stream", headers={"Cache-Control": "no-cache"})


@app.post("/api/cctv/{lot_id}/detections")
def cctv_detections(lot_id: int, req: DetectionsRequest):
    feed = S.hub.get(lot_id)
    if not feed:
        raise HTTPException(404, f"Lot {lot_id} not found")
    try:
        feed.apply_detections(req.occupied_spots)
    except ValueError as exc:
        raise HTTPException(400, str(exc))
    return feed.snapshot()


app.mount("/", StaticFiles(directory=Path(__file__).resolve().parent.parent / "frontend", html=True), name="ui")
