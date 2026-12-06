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
from datetime import timedelta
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


BIG_ERROR = 5  # vessels; "large error" threshold for the business metric (P-27)


def error_metrics(y, yhat, naive) -> dict[str, float]:
    """P-27 metrics. MAE stays the selection criterion (P-22); the others are reported.

    - mase: MAE / MAE of persistence on the same hours (< 1 beats "tomorrow = today");
    - rmse: penalises large errors; bias: mean(yhat - y);
    - big_error_pct: share of hours with |error| > BIG_ERROR vessels.
    """
    y, yhat, naive = (np.asarray(a, dtype=float) for a in (y, yhat, naive))
    e = yhat - y
    naive_mae = float(np.mean(np.abs(naive - y)))
    return {
        "mae": round(float(np.mean(np.abs(e))), 3),
        "mase": round(float(np.mean(np.abs(e))) / naive_mae, 3) if naive_mae > 0 else float("nan"),
        "rmse": round(float(np.sqrt(np.mean(e**2))), 3),
        "bias": round(float(np.mean(e)), 3),
        "big_error_pct": round(100 * float(np.mean(np.abs(e) > BIG_ERROR)), 1),
        "n": int(y.size),
    }


def psi(edges: list[float], expected: list[float], actual, eps: float = 1e-4) -> float:
    """Population Stability Index of `actual` against reference bins."""
    actual = np.asarray(actual, dtype=float)
    actual = actual[~np.isnan(actual)]
    if actual.size == 0:
        return float("nan")
    counts = np.bincount(np.searchsorted(edges, actual, side="right"), minlength=len(edges) + 1)
    a = np.clip(counts / counts.sum(), eps, None)
    e = np.clip(np.asarray(expected, dtype=float), eps, None)
    return float(np.sum((a - e) * np.log(a / e)))


@dataclass
class ChampionMeta:
    """What is served, per port (P-26)."""

    kinds: dict[str, str]  # port -> predictor kind
    version: int
    trained_until: str  # last target_time used in training (UTC)
    features: list[str] = field(default_factory=lambda: list(FEATURES))
    walk_forward_mae: dict[str, dict[str, float]] = field(default_factory=dict)
    walk_forward_metrics: dict[str, dict[str, dict[str, float]]] = field(default_factory=dict)
    mlflow_run_id: str | None = None
    reason: str = ""


# Features watched for input drift (PSI) and the reference bins saved at training.
DRIFT_FEATURES = ["anchored", "berthed", "arrivals_24h", "berthings_24h", "anchored_mean24"]


INPUT_WINDOW_H = 48  # input drift is checked on the last 48 h
PRED_WINDOW_H = 24 * 7  # prediction drift on the last 7 days


def _natural_psi_p95(
    g: pl.DataFrame, col: str, ref: dict, window_h: int, stride_h: int = 24
) -> float | None:
    """p95 of the PSI of rolling windows INSIDE the training data (P-27).

    Hourly series are autocorrelated, so a short window never looks like the whole
    reference: the fixed 0.25 rule of thumb (made for independent samples) fires all
    the time. The alert threshold is therefore the PSI that windows with no drift
    reach anyway.
    """
    g = g.sort("t")
    start, end = g["t"].min(), g["t"].max()
    vals, w = [], start
    while w + timedelta(hours=window_h) <= end:
        s = g.filter((pl.col("t") >= w) & (pl.col("t") < w + timedelta(hours=window_h)))
        vals.append(psi(ref["edges"], ref["fractions"], s[col].cast(pl.Float64).to_numpy()))
        w += timedelta(hours=stride_h)
    vals = [v for v in vals if v == v]
    return round(float(np.quantile(vals, 0.95)), 3) if len(vals) >= 3 else None


def reference_distribution(df: pl.DataFrame, n_bins: int = 10) -> dict:
    """Per port: decile edges and fractions of the training data (for PSI), plus the
    calibrated alert threshold `psi_p95` (P-27).

    "target" is included as the reference for prediction drift.
    """
    ref: dict = {}
    for (port,), g in df.group_by(["port"], maintain_order=True):
        ref[port] = {}
        for col in [*DRIFT_FEATURES, "target"]:
            x = g[col].cast(pl.Float64).drop_nulls().to_numpy()
            qs = np.unique(np.quantile(x, np.linspace(0, 1, n_bins + 1)[1:-1]))
            counts = np.bincount(np.searchsorted(qs, x, side="right"), minlength=len(qs) + 1)
            entry = {"edges": qs.tolist(), "fractions": (counts / counts.sum()).tolist()}
            window = PRED_WINDOW_H if col == "target" else INPUT_WINDOW_H
            entry["psi_p95"] = _natural_psi_p95(g, col, entry, window)
            entry["window_h"] = window
            ref[port][col] = entry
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
