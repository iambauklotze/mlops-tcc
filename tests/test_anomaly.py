"""Flow anomalies and prediction-log dedup on SYNTHETIC data (no real AIS)."""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from pathlib import Path

import numpy as np
import polars as pl

from ml.anomaly import current_status, inject, robust_z, score, zscore_flags
from serving.monitor import read_log

T0 = datetime(2026, 11, 1, tzinfo=UTC)


def _series(n: int = 24 * 10, seed: int = 0) -> pl.DataFrame:
    rng = np.random.default_rng(seed)
    rows = []
    for port in ("rio", "santos"):
        base = 20 + rng.normal(0, 1, n).round()
        rows.append(
            pl.DataFrame(
                {
                    "port": [port] * n,
                    "t": [T0 + timedelta(hours=h) for h in range(n)],
                    "anchored": base,
                    "berthed": 15 + rng.normal(0, 1, n).round(),
                    "arrivals_24h": 7 + rng.normal(0, 1, n).round(),
                    "berthings_24h": 7 + rng.normal(0, 1, n).round(),
                }
            )
        )
    return pl.concat(rows)


def test_robust_z_uses_only_the_past() -> None:
    x = np.r_[np.full(100, 20.0), 40.0, np.full(10, 20.0)]
    z = robust_z(x)
    assert np.isnan(z[:48]).all()  # not enough history yet
    assert z[100] > 3  # the spike
    assert abs(z[105]) < 3  # the spike does not move the median much afterwards


def test_injected_anomalies_are_mostly_caught_by_the_z_score() -> None:
    df = _series()
    injected, log = inject(df, n_per_port=6, seed=1)
    assert injected["synthetic_anomaly"].sum() > 0
    flags = zscore_flags(injected).sort("port", "t")
    inj = injected.sort("port", "t")
    rio = inj["port"] == "rio"
    res = score(
        flags.filter(pl.col("port") == "rio")["z_flag"].to_numpy(),
        inj.filter(rio)["synthetic_anomaly"].to_numpy(),
        [i for p, i in log if p == "rio"],
    )
    assert res["recall_eventos"] >= 0.5


def test_current_status_flags_a_spike_at_t() -> None:
    df = _series()
    t = df["t"].max()
    spiked = df.with_columns(
        pl.when((pl.col("port") == "rio") & (pl.col("t") == t))
        .then(60.0)
        .otherwise(pl.col("anchored"))
        .alias("anchored")
    )
    st = current_status(spiked, t)
    assert st["rio"]["status"] == "anomalia" and st["rio"]["z_anchored"] > 3
    assert st["santos"]["status"] == "normal"


def test_log_keeps_the_first_prediction_per_hour(tmp_path: Path) -> None:
    t = datetime(2026, 12, 6, 4, tzinfo=UTC)
    rec = {
        "t": t.isoformat(),
        "target_time": (t + timedelta(hours=12)).isoformat(),
        "port": "rio",
        "kind": "forest",
        "anchored_now": 20,
        "features": {"seasonal_median": 19.0},
    }
    path = tmp_path / "log.jsonl"
    path.write_text(
        json.dumps(rec | {"champion_version": 1, "yhat": 19.5})
        + "\n"
        + json.dumps(rec | {"champion_version": 2, "yhat": 22.0})
        + "\n"
    )
    log = read_log(path)
    assert log.height == 1 and log["yhat"][0] == 19.5
