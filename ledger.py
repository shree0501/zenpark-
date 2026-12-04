"""Tamper-evident, hash-chained ledger for the decentralized parking network.
Every booking/cancellation/payout split is a block whose hash covers the previous block's hash."""
import hashlib
import json
from datetime import datetime, timezone

NETWORK_FEE = 0.10  # share kept by the network; the lot owner node receives the rest


def _hash(idx: int, ts: str, kind: str, payload: str, prev: str) -> str:
    return hashlib.sha256(f"{idx}|{ts}|{kind}|{payload}|{prev}".encode()).hexdigest()


def append(conn, kind: str, payload: dict) -> dict:
    """Call inside an open write transaction."""
    last = conn.execute("SELECT idx, hash FROM ledger ORDER BY idx DESC LIMIT 1").fetchone()
    idx = last["idx"] + 1 if last else 0
    prev = last["hash"] if last else "0" * 64
    ts = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    body = json.dumps(payload, sort_keys=True, separators=(",", ":"))
    digest = _hash(idx, ts, kind, body, prev)
    conn.execute("INSERT INTO ledger(idx,ts,kind,payload,prev_hash,hash) VALUES (?,?,?,?,?,?)",
                 (idx, ts, kind, body, prev, digest))
    return {"idx": idx, "hash": digest}


def verify(conn) -> dict:
    prev, count = "0" * 64, 0
    for row in conn.execute("SELECT * FROM ledger ORDER BY idx"):
        expected = _hash(row["idx"], row["ts"], row["kind"], row["payload"], row["prev_hash"])
        if row["idx"] != count or row["prev_hash"] != prev or row["hash"] != expected:
            return {"valid": False, "blocks": count, "broken_at": row["idx"]}
        prev, count = row["hash"], count + 1
    return {"valid": True, "blocks": count, "broken_at": None}


def recent(conn, limit: int = 10) -> list[dict]:
    rows = conn.execute("SELECT * FROM ledger ORDER BY idx DESC LIMIT ?", (limit,)).fetchall()
    return [{**dict(r), "payload": json.loads(r["payload"])} for r in rows]
