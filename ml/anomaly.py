"""Flow anomalies per port (P-18 section 10): secondary persona, the maritime agent.

Main method: robust z-score of the hourly anchored queue and of arrivals in 24 h,
against the median and MAD of the previous 7 days (past only). Alert if |z| > 3.
Comparison: Isolation Forest on the hourly vector, fitted on the previous 7 days.

Evaluation uses SYNTHETIC anomalies injected into the real series (labelled as
synthetic): queue spikes, queue drops and arrival surges, in blocks of 3 to 6 hours.
Real anomalies, if any happen, are analysed qualitatively.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import polars as pl
from sklearn.ensemble import IsolationForest

Z_SERIES = ["anchored", "arrivals_24h"]
IF_FEATURES = ["anchored", "berthed", "arrivals_24h", "berthings_24h"]
WINDOW_H = 24 * 7
MIN_HISTORY_H = 48
Z_ALERT = 3.0


def robust_z(values: np.ndarray, window: int = WINDOW_H, min_history: int = MIN_HISTORY_H):
    """z[i] = (x[i] - median(past)) / (1.4826 * MAD(past)), past = previous `window` hours."""
    x = np.asarray(values, dtype=float)
    z = np.full(x.size, np.nan)
    for i in range(x.size):
        hist = x[max(0, i - window) : i]
        hist = hist[~np.isnan(hist)]
        if hist.size < min_history:
            continue
        med = np.median(hist)
        mad = np.median(np.abs(hist - med)) * 1.4826
        z[i] = (x[i] - med) / max(mad, 0.5)  # floor: integer counts often have MAD 0
    return z


def zscore_flags(df: pl.DataFrame) -> pl.DataFrame:
    """Per port, z of each series and the alert flag (|z| > 3 on any series)."""
    out = []
    for (_port,), g in df.sort("t").group_by(["port"], maintain_order=True):
        cols = {f"z_{s}": robust_z(g[s].to_numpy()) for s in Z_SERIES}
        zmax = np.nanmax(np.abs(np.vstack(list(cols.values()))), axis=0, initial=0.0)
        out.append(
            g.select("port", "t").with_columns(
                *[pl.Series(k, v) for k, v in cols.items()],
                pl.Series("z_flag", zmax > Z_ALERT),
            )
        )
    return pl.concat(out)


def iforest_flags(df: pl.DataFrame, quantile: float = 0.99, seed: int = 0) -> pl.DataFrame:
    """Per port, each day is scored by an Isolation Forest fitted on the previous 7 days.

    An hour is flagged if it is more anomalous than `quantile` of the training hours.
    """
    out = []
    for (_port,), g in df.sort("t").group_by(["port"], maintain_order=True):
        X = g.select(IF_FEATURES).to_numpy().astype(float)
        flags = np.zeros(len(g), dtype=bool)
        for start in range(WINDOW_H, len(g), 24):
            train = X[start - WINDOW_H : start]
            model = IsolationForest(n_estimators=100, random_state=seed).fit(train)
            thr = np.quantile(-model.score_samples(train), quantile)
            flags[start : start + 24] = -model.score_samples(X[start : start + 24]) > thr
        out.append(g.select("port", "t").with_columns(pl.Series("if_flag", flags)))
    return pl.concat(out)


def current_status(series: pl.DataFrame, t, seed: int = 0) -> dict:
    """Anomaly status at hour t per port, using only the hours before t as history.

    `series` has (port, t, anchored, berthed, arrivals_24h, berthings_24h) for a window
    of at least 7 days + 1 hour. The z-score is the alert (P-18); the Isolation Forest
    verdict is shown for comparison.
    """
    out: dict = {}
    for (port,), g in series.sort("t").group_by(["port"], maintain_order=True):
        g = g.filter(pl.col("t") <= t)
        if g.is_empty() or g["t"][-1] != t:
            out[port] = {"status": "sem dados"}
            continue
        entry: dict = {}
        for s in Z_SERIES:
            z = robust_z(g[s].to_numpy())[-1]
            entry[f"z_{s}"] = None if np.isnan(z) else round(float(z), 2)
            entry[s] = float(g[s][-1])
        zs = [abs(v) for k, v in entry.items() if k.startswith("z_") and v is not None]
        entry["alerta"] = bool(zs) and max(zs) > Z_ALERT
        X = g.select(IF_FEATURES).to_numpy().astype(float)
        if len(X) > MIN_HISTORY_H:
            train = X[-WINDOW_H - 1 : -1]
            model = IsolationForest(n_estimators=100, random_state=seed).fit(train)
            thr = np.quantile(-model.score_samples(train), 0.99)
            entry["isolation_forest_alerta"] = bool(-model.score_samples(X[-1:])[0] > thr)
        entry["status"] = "anomalia" if entry["alerta"] else "normal"
        out[port] = entry
    return out


@dataclass(frozen=True)
class Injection:
    kind: str  # pico_fila | queda_fila | surto_chegadas
    start: int
    length: int
    size: float


def inject(
    df: pl.DataFrame, n_per_port: int = 12, seed: int = 0, skip_h: int = WINDOW_H
) -> tuple[pl.DataFrame, list[tuple[str, Injection]]]:
    """Copy of `df` with SYNTHETIC anomalies and a `synthetic_anomaly` label column."""
    rng = np.random.default_rng(seed)
    parts, log = [], []
    for (port,), g in df.sort("t").group_by(["port"], maintain_order=True):
        a = g["anchored"].to_numpy().astype(float)
        arr = g["arrivals_24h"].to_numpy().astype(float)
        label = np.zeros(len(g), dtype=bool)
        sd_a, sd_arr = max(float(np.std(a)), 1.0), max(float(np.std(arr)), 1.0)
        slots = list(range(skip_h, len(g) - 8, 12))  # non-overlapping candidate starts
        for start in sorted(rng.choice(slots, size=min(n_per_port, len(slots)), replace=False)):
            kind = rng.choice(["pico_fila", "queda_fila", "surto_chegadas"])
            length = int(rng.integers(3, 7))
            sl = slice(start, start + length)
            if kind == "pico_fila":
                size = round(float(rng.uniform(2.5, 4)) * sd_a)
                a[sl] += size
            elif kind == "queda_fila":
                size = round(float(rng.uniform(2.5, 4)) * sd_a)
                a[sl] = np.clip(a[sl] - size, 0, None)
            else:
                size = round(float(rng.uniform(2.5, 4)) * sd_arr)
                arr[sl] += size
            label[sl] = True
            log.append((port, Injection(str(kind), int(start), length, size)))
        parts.append(
            g.with_columns(
                pl.Series("anchored", a),
                pl.Series("arrivals_24h", arr),
                pl.Series("synthetic_anomaly", label),
            )
        )
    return pl.concat(parts), log


def score(flags: np.ndarray, label: np.ndarray, injections: list[Injection], hours_per_day=24):
    """Event recall (an injected block counts as found if any of its hours is flagged),
    hour precision and false alarms per day on clean hours."""
    found = sum(bool(flags[i.start : i.start + i.length].any()) for i in injections)
    tp = int((flags & label).sum())
    fp = int((flags & ~label).sum())
    clean_days = (~label).sum() / hours_per_day
    return {
        "recall_eventos": round(found / max(len(injections), 1), 3),
        "precisao_horas": round(tp / max(tp + fp, 1), 3),
        "alarmes_falsos_dia": round(fp / max(clean_days, 1e-9), 2),
    }
