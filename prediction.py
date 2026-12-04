"""Spot prediction: wraps the trained model and returns occupancy (0..1) for a lot profile at a time."""
from datetime import datetime

import joblib

from ml.synthetic import features
from ml.train import MODEL_PATH, train


class Predictor:
    def __init__(self, model):
        self.model = model

    def occupancy(self, profile: str, dt: datetime) -> float:
        value = float(self.model.predict([features(profile, dt)])[0])
        return min(max(value, 0.0), 1.0)


def load_predictor() -> Predictor:
    if MODEL_PATH.exists():
        return Predictor(joblib.load(MODEL_PATH))
    model, _ = train(weeks=8)
    return Predictor(model)
