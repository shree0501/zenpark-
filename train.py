"""Trains the occupancy model.  Run:  python -m ml.train"""
import os
from pathlib import Path

import joblib
from sklearn.ensemble import GradientBoostingRegressor
from sklearn.metrics import mean_absolute_error, r2_score
from sklearn.model_selection import train_test_split

from ml.synthetic import make_dataset

MODEL_PATH = Path(os.getenv("ZENPARK_MODEL", Path(__file__).parent / "model.joblib"))


def train(weeks: int = 12, seed: int = 0, save: bool = True):
    X, y = make_dataset(weeks, seed)
    X_tr, X_te, y_tr, y_te = train_test_split(X, y, test_size=0.2, random_state=seed)
    model = GradientBoostingRegressor(n_estimators=300, max_depth=5, learning_rate=0.08, random_state=seed).fit(X_tr, y_tr)
    pred = model.predict(X_te)
    metrics = {"mae": float(mean_absolute_error(y_te, pred)), "r2": float(r2_score(y_te, pred))}
    if save:
        MODEL_PATH.parent.mkdir(parents=True, exist_ok=True)
        joblib.dump(model, MODEL_PATH)
    return model, metrics


if __name__ == "__main__":
    _, m = train()
    print(f"Model saved to {MODEL_PATH}\nHold-out MAE: {m['mae']:.3f} (occupancy fraction)  R2: {m['r2']:.3f}")
    print("Note: trained on synthetic data, so this measures fit to the simulated demand patterns.")
