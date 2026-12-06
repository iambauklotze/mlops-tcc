"""Plan B predictors (P-22, P-26): four models and two baselines, one interface.

A "predictor" is a baseline rule or a fitted model. The serving layer and the
champion/challenger logic treat them the same way, so a baseline can be the
champion when no model beats it (honest default, P-18 section 7).

P-26: models predict the 12 h CHANGE of the queue (target - anchored now) and the
forecast is `anchored now + predicted change`. The champion is chosen per port.
"""

from __future__ import annotations

import json
import shutil
from collections.abc import Callable
from dataclasses import asdict, dataclass, field
from pathlib import Path

import joblib
import numpy as np
import polars as pl
from sklearn.ensemble import HistGradientBoostingRegressor, RandomForestRegressor
from sklearn.linear_model import Ridge
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler
from sklearn.tree import DecisionTreeRegressor

from features.queue import FEATURES

BASELINES = ("persistence", "seasonal")

# Candidate models (P-26). Hyperparameters are fixed, simple and conservative:
# with ~3 weeks of test data, tuning would mostly fit noise.
MODELS: dict[str, Callable[[], object]] = {
    "linear": lambda: make_pipeline(StandardScaler(), Ridge(alpha=1.0)),
    "tree": lambda: DecisionTreeRegressor(max_depth=5, min_samples_leaf=20, random_state=0),
    "forest": lambda: RandomForestRegressor(
        n_estimators=300, min_samples_leaf=10, max_features=0.5, random_state=0, n_jobs=-1
    ),
    "gbm": lambda: HistGradientBoostingRegressor(
        loss="absolute_error",
        learning_rate=0.05,
        max_iter=300,
        max_leaf_nodes=15,
        min_samples_leaf=20,
        l2_regularization=1.0,
        random_state=0,
    ),
}
KINDS = BASELINES + tuple(MODELS)
LABELS = {
    "persistence": "persistência",
    "seasonal": "sazonal",
    "linear": "regressão linear",
    "tree": "árvore de decisão",
    "forest": "random forest",
    "gbm": "gradient boosting",
}


def fit(kind: str, train: pl.DataFrame):
    """Fit a model on the 12 h change of the queue."""
    model = MODELS[kind]()
    change = train["target"].to_numpy() - train["anchored"].to_numpy()
    model.fit(train.select(FEATURES).to_numpy(), change)
    return model


def predict(kind: str, rows: pl.DataFrame, model=None) -> np.ndarray:
    """Predicted queue at t + 12 h for each row (never negative)."""
    now = rows["anchored"].cast(pl.Float64).to_numpy()
    if kind == "persistence":
        return now
    if kind == "seasonal":
        return rows["seasonal_median"].to_numpy()
    if kind in MODELS:
        if model is None:
            raise ValueError(f"{kind} predictor needs a fitted model")
        return np.clip(now + model.predict(rows.select(FEATURES).to_numpy()), 0, None)
    raise ValueError(f"unknown predictor kind: {kind}")


def mae(y, yhat) -> float:
    return float(np.mean(np.abs(np.asarray(y, dtype=float) - np.asarray(yhat, dtype=float))))


@dataclass
class ChampionMeta:
    """What is served, per port (P-26)."""

    kinds: dict[str, str]  # port -> predictor kind
    version: int
    trained_until: str  # last target_time used in training (UTC)
    features: list[str] = field(default_factory=lambda: list(FEATURES))
    walk_forward_mae: dict[str, dict[str, float]] = field(default_factory=dict)
    mlflow_run_id: str | None = None
    reason: str = ""


# Features watched for input drift (PSI) and the reference bins saved at training.
DRIFT_FEATURES = ["anchored", "berthed", "arrivals_24h", "berthings_24h", "anchored_mean24"]


def reference_distribution(df: pl.DataFrame, n_bins: int = 10) -> dict:
    """Per port: decile edges and fractions of the training data (for PSI).

    "target" is included as the reference for prediction drift.
    """
    ref: dict = {}
    for (port,), g in df.group_by(["port"], maintain_order=True):
        ref[port] = {}
        for col in [*DRIFT_FEATURES, "target"]:
            x = g[col].cast(pl.Float64).drop_nulls().to_numpy()
            qs = np.unique(np.quantile(x, np.linspace(0, 1, n_bins + 1)[1:-1]))
            counts = np.bincount(np.searchsorted(qs, x, side="right"), minlength=len(qs) + 1)
            ref[port][col] = {"edges": qs.tolist(), "fractions": (counts / counts.sum()).tolist()}
    return ref


def save_champion(
    dir_: Path,
    meta: ChampionMeta,
    models: dict[str, object],
    extra: dict[str, str] | None = None,
) -> None:
    """Write meta.json, one joblib per model kind in use and extra text files.
    The previous champion is kept as a single backup (`champion.old`)."""
    tmp = dir_.with_name(dir_.name + ".tmp")
    if tmp.exists():
        shutil.rmtree(tmp)
    tmp.mkdir(parents=True)
    for kind in set(meta.kinds.values()) & set(MODELS):
        joblib.dump(models[kind], tmp / f"{kind}.joblib")
    for name, text in (extra or {}).items():
        (tmp / name).write_text(text, encoding="utf-8")
    (tmp / "meta.json").write_text(json.dumps(asdict(meta), indent=2), encoding="utf-8")
    old = dir_.with_name(dir_.name + ".old")
    if dir_.exists():
        if old.exists():
            shutil.rmtree(old)
        dir_.rename(old)
    tmp.rename(dir_)


def load_champion(dir_: Path) -> tuple[ChampionMeta, dict[str, object]]:
    meta = ChampionMeta(**json.loads((dir_ / "meta.json").read_text(encoding="utf-8")))
    models = {k: joblib.load(dir_ / f"{k}.joblib") for k in set(meta.kinds.values()) & set(MODELS)}
    return meta, models
