"""SQLite storage (lots, bookings, ledger) with seed data."""
import os
import sqlite3
from contextlib import contextmanager

from backend import ledger

SEED_LOTS = [
    # name, profile, capacity, base_rate (INR/hr), owner node, lat, lng
    ("Hinjewadi Tech Park Lot", "office", 40, 40.0, "Node Alpha", 18.5913, 73.7389),
    ("Viman Nagar Mall Basement", "mall", 60, 50.0, "Node Beta", 18.5620, 73.9170),
    ("Pune Station Deck", "station", 50, 30.0, "Node Gamma", 18.5286, 73.8746),
    ("Gahunje Stadium North", "stadium", 80, 60.0, "Node Alpha", 18.6741, 73.7068),
]

SCHEMA = """
CREATE TABLE IF NOT EXISTS lots(
  id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL, profile TEXT NOT NULL, capacity INTEGER NOT NULL,
  base_rate REAL NOT NULL, owner TEXT NOT NULL, lat REAL, lng REAL);
CREATE TABLE IF NOT EXISTS bookings(
  id INTEGER PRIMARY KEY AUTOINCREMENT, lot_id INTEGER NOT NULL, spot INTEGER NOT NULL, user TEXT NOT NULL,
  start TEXT NOT NULL, end TEXT NOT NULL, price REAL NOT NULL, status TEXT NOT NULL DEFAULT 'CONFIRMED',
  refund REAL NOT NULL DEFAULT 0, created TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS idx_bookings_lot_time ON bookings(lot_id, status, start, end);
CREATE INDEX IF NOT EXISTS idx_bookings_user ON bookings(user);
CREATE TABLE IF NOT EXISTS ledger(
  idx INTEGER PRIMARY KEY, ts TEXT NOT NULL, kind TEXT NOT NULL, payload TEXT NOT NULL,
  prev_hash TEXT NOT NULL, hash TEXT NOT NULL);
"""


@contextmanager
def connect():
    conn = sqlite3.connect(os.getenv("ZENPARK_DB", "zenpark.db"), isolation_level=None, timeout=10)
    conn.row_factory = sqlite3.Row
    try:
        yield conn
    finally:
        conn.close()


@contextmanager
def tx(conn):
    """Write transaction: takes the write lock up front so spot assignment cannot race."""
    conn.execute("BEGIN IMMEDIATE")
    try:
        yield
        conn.execute("COMMIT")
    except BaseException:
        conn.execute("ROLLBACK")
        raise


def init_db() -> None:
    with connect() as conn:
        conn.executescript(SCHEMA)
        with tx(conn):
            if conn.execute("SELECT COUNT(*) FROM lots").fetchone()[0] == 0:
                conn.executemany(
                    "INSERT INTO lots(name,profile,capacity,base_rate,owner,lat,lng) VALUES (?,?,?,?,?,?,?)", SEED_LOTS)
            if conn.execute("SELECT COUNT(*) FROM ledger").fetchone()[0] == 0:
                ledger.append(conn, "GENESIS", {"network": "ZenPark"})


def list_lots() -> list[dict]:
    with connect() as conn:
        return [dict(r) for r in conn.execute("SELECT * FROM lots ORDER BY id")]


def get_lot(lot_id: int):
    with connect() as conn:
        row = conn.execute("SELECT * FROM lots WHERE id=?", (lot_id,)).fetchone()
        return dict(row) if row else None
