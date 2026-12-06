"""Plan B predictors (P-22): gradient boosting and the two baselines, one interface.

A "predictor" is either the trained model or a baseline rule. The serving layer and
the champion/challenger logic treat them the same way, so a baseline can be the
champion when the model does not beat it (honest default, P-18 section 7).
"""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from pathlib import Path

import joblib
import numpy as np
import polars as pl
from sklearn.ensemble import HistGradientBoostingRegressor

from features.queue import FEATURES

KINDS = ("gbm", "persistence", "seasonal")
MODEL_PARAMS = {
    "loss": "absolute_error",  # the metric is MAE (P-22)
    "learning_rate": 0.05,
    "max_iter": 300,
    "max_leaf_nodes": 15,
    "min_samples_leaf": 20,
    "l2_regularization": 1.0,
    "random_state": 0,
}


def fit_gbm(train: pl.DataFrame) -> HistGradientBoostingRegressor:
    model = HistGradientBoostingRegressor(**MODEL_PARAMS)
    model.fit(train.select(FEATURES).to_numpy(), train["target"].to_numpy())
    return model


def predict(kind: str, rows: pl.DataFrame, model=None) -> np.ndarray:
    """Predicted queue at t + 12 h for each row (rounding is left to the caller)."""
    if kind == "persistence":
        return rows["anchored"].cast(pl.Float64).to_numpy()
    if kind == "seasonal":
        return rows["seasonal_median"].to_numpy()
    if kind == "gbm":
        if model is None:
            raise ValueError("gbm predictor needs a fitted model")
        return np.clip(model.predict(rows.select(FEATURES).to_numpy()), 0, None)
    raise ValueError(f"unknown predictor kind: {kind}")


def mae(y, yhat) -> float:
    return float(np.mean(np.abs(np.asarray(y, dtype=float) - np.asarray(yhat, dtype=float))))


@dataclass
class ChampionMeta:
    kind: str
    version: int
    trained_until: str  # last target_time used in training (UTC ISO)
    features: list[str] = field(default_factory=lambda: list(FEATURES))
    walk_forward_mae: dict[str, dict[str, float]] = field(default_factory=dict)
    mlflow_run_id: str | None = None
    reason: str = ""


def save_champion(dir_: Path, meta: ChampionMeta, model=None) -> None:
    """Write the served predictor: meta.json (+ model.joblib for gbm). Atomic swap."""
    tmp = dir_.with_name(dir_.name + ".tmp")
    tmp.mkdir(parents=True, exist_ok=True)
    if meta.kind == "gbm":
        joblib.dump(model, tmp / "model.joblib")
    (tmp / "meta.json").write_text(json.dumps(asdict(meta), indent=2), encoding="utf-8")
    if dir_.exists():
        old = dir_.with_name(dir_.name + ".old")
        if old.exists():
            for f in old.iterdir():
                f.unlink()
            old.rmdir()
        dir_.rename(old)
    tmp.rename(dir_)


def load_champion(dir_: Path):
    meta = ChampionMeta(**json.loads((dir_ / "meta.json").read_text(encoding="utf-8")))
    model = joblib.load(dir_ / "model.joblib") if meta.kind == "gbm" else None
    return meta, model
