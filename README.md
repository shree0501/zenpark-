# 🅿️ ZenPark: AI-Based Parking Spot Prediction System

A parking platform that **predicts spot availability**, supports **pre-booking**, applies **dynamic pricing**, runs on a **decentralized parking network**, and shows a **real-time CCTV feed**.

## Features
| Feature | How it works |
|---|---|
| Spot prediction | Gradient Boosting model (scikit-learn) predicts lot occupancy by hour, weekday, lot type and events. |
| Pre-booking | Reserve a spot up to 7 days ahead. Overlap-safe spot assignment inside a write-locked SQLite transaction; refund if cancelled at least 1 hour before the start. |
| Dynamic pricing | Hourly rate = base rate × demand multiplier (0.8× to 1.8×) from the predicted occupancy, plus an event surge. |
| Decentralized network | Lots belong to independent owner nodes. Every booking and cancellation is a block in a SHA-256 hash-chained ledger with a 90% owner / 10% network fee split. Tampering is detected by `/api/network/verify`. |
| Real-time CCTV | Server-Sent Events stream a live view of every spot (free / occupied / reserved). A real camera pipeline can post detections to `/api/cctv/{lot_id}/detections`. |

## Architecture
```
Browser (HTML/JS) ──REST + SSE──► FastAPI (backend/)
                                   ├── prediction.py ◄── ml/ (model training)
                                   ├── pricing.py
                                   ├── ledger.py  (hash chain)
                                   ├── cctv.py    (live occupancy feed)
                                   └── db.py      (SQLite)
```

## Project layout
```
backend/   FastAPI app, prediction, pricing, ledger, CCTV feed, database
frontend/  single-page UI (HTML, CSS, JS, no build step)
ml/        synthetic data generator and model training
tests/     pytest suite
```

## Run it
```bash
python -m venv .venv && source .venv/bin/activate     # Windows: .venv\Scripts\activate
pip install -r requirements.txt
uvicorn backend.main:app --reload
```
Open http://localhost:8000. The model trains automatically on first start (a few seconds), or run `python -m ml.train` to see its hold-out error. API docs: http://localhost:8000/docs

Docker: `docker build -t zenpark . && docker run -p 8000:8000 zenpark`

## Tests
```bash
pytest
```

## What is real and what is simulated (be upfront about this)
- **Training data is synthetic.** It is generated from realistic demand curves (office, mall, station, stadium). Replace `ml/synthetic.py` with historical sensor or booking data to use real demand.
- **The CCTV feed is simulated** from the same patterns. The detection endpoint is ready for a real YOLO/OpenCV pipeline.
- **The decentralized network is a single-process simulation:** a hash-chained ledger with owner-node revenue sharing. It has no peer-to-peer consensus or smart contracts yet.

## Next steps
Real camera detection with YOLO, payment gateway, authentication (JWT), peer-to-peer ledger sync with consensus, map view, and mobile app.
