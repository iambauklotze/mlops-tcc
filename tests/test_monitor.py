"""Monitoring and champion/challenger rules on SYNTHETIC data (no real AIS)."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import numpy as np
import polars as pl

from ml.planb import DRIFT_FEATURES, error_metrics, reference_distribution
from scripts.planb_train import challenger_vs_champion
from serving.monitor import _drift_entry, performance, psi, render_html, triggers

NOW = datetime(2026, 12, 8, 12, tzinfo=UTC)


def test_psi_is_small_for_same_distribution_and_large_for_a_shift() -> None:
    rng = np.random.default_rng(0)
    ref = rng.normal(20, 3, 5000)
    edges = np.quantile(ref, np.linspace(0, 1, 11)[1:-1]).tolist()
    fr = (np.bincount(np.searchsorted(edges, ref, side="right"), minlength=10) / ref.size).tolist()
    assert psi(edges, fr, rng.normal(20, 3, 500)) < 0.1
    assert psi(edges, fr, rng.normal(28, 3, 500)) > 0.25


def _log_and_counts(err_model: float, n: int = 30):
    ts = [NOW - timedelta(hours=12 + k) for k in range(n)]
    log = pl.DataFrame(
        {
            "t": ts,
            "target_time": [t + timedelta(hours=12) for t in ts],
            "port": ["rio"] * n,
            "kind": ["forest"] * n,
            "version": [1] * n,
            "yhat": [20.0 + err_model] * n,
            "anchored_now": [21.0] * n,  # persistence misses by 1
            "seasonal": [22.0] * n,  # seasonal misses by 2
        }
    )
    counts = pl.DataFrame(
        {"t": [t + timedelta(hours=12) for t in ts], "port": ["rio"] * n, "anchored": [20] * n},
        schema={"t": pl.Datetime("us", "UTC"), "port": pl.Utf8, "anchored": pl.Int32},
    )
    return log, counts


def test_delayed_labels_are_joined_and_compared_with_baselines() -> None:
    log, counts = _log_and_counts(err_model=0.5)
    p = performance(log, counts, NOW)
    s = p["rio"]["72h"]
    assert s["n"] == 30
    assert (s["mae_champion"], s["mae_persistence"], s["mae_seasonal"]) == (0.5, 1.0, 2.0)
    assert triggers(p, {}, str(NOW - timedelta(days=1)), NOW) == []


def test_champion_worse_than_baseline_triggers_retraining() -> None:
    log, counts = _log_and_counts(err_model=1.5)
    reasons = triggers(performance(log, counts, NOW), {}, str(NOW - timedelta(days=1)), NOW)
    assert any("pior que o melhor baseline" in r for r in reasons)


def test_old_model_and_drift_trigger_retraining() -> None:
    drift = {"rio": {"anchored": {"psi": 4.4, "threshold": 4.0, "level": "alerta", "n": 48}}}
    reasons = triggers({}, drift, str(NOW - timedelta(days=9)), NOW)
    assert len(reasons) == 2


def test_drift_threshold_is_calibrated_on_windows_without_drift() -> None:
    """P-27: autocorrelated hourly windows reach a high PSI with no drift at all."""
    rng = np.random.default_rng(1)
    t0 = datetime(2026, 11, 1, tzinfo=UTC)
    n = 24 * 21
    # slow random walk: realistic queue level that wanders over days
    level = 20 + np.cumsum(rng.normal(0, 0.4, n))
    df = pl.DataFrame(
        {
            "t": [t0 + timedelta(hours=h) for h in range(n)],
            "port": ["rio"] * n,
            **{f: level.round() for f in DRIFT_FEATURES},
            "target": level.round(),
        }
    )
    ref = reference_distribution(df)["rio"]["anchored"]
    assert ref["psi_p95"] is not None and ref["psi_p95"] > 0.25  # 0.25 would always alarm
    entry = _drift_entry(ref["psi_p95"] * 0.5, ref, 48)
    assert entry["level"] == "ok"
    assert _drift_entry(ref["psi_p95"] * 2, ref, 48)["level"] == "alerta"


def test_error_metrics_relative_to_persistence() -> None:
    y = np.array([10.0, 12.0, 14.0, 20.0])
    naive = np.array([11.0, 11.0, 15.0, 13.0])  # MAE 2.5, one big miss
    model = np.array([10.5, 12.5, 13.5, 18.0])  # MAE 0.875
    m = error_metrics(y, model, naive)
    assert m["mae"] == 0.875 and m["mase"] == 0.35
    assert m["big_error_pct"] == 0.0
    assert error_metrics(y, naive, naive)["big_error_pct"] == 25.0


def test_report_renders_without_labels_yet() -> None:
    r = {
        "generated_at": NOW.isoformat(),
        "champion": {"kinds": {"rio": "forest"}, "version": 1, "trained_until": "x"},
        "data_quality": {"level": "ok"},
        "input_drift": {},
        "prediction_drift": {"rio": {"psi": None, "level": "sem dados", "n": 3}},
        "performance": {"rio": {"24h": {"n": 0}, "72h": {"n": 0}}},
        "retrain_recommended": False,
        "retrain_reasons": [],
    }
    assert "<table>" in render_html(r)


def test_challenger_needs_to_win_the_latest_week_to_replace_the_method() -> None:
    res = pl.DataFrame(
        {
            "fold": ["a", "a", "b", "b", "b", "b"],
            "port": ["rio", "rio", "rio", "rio", "santos", "santos"],
            "kind": ["forest", "gbm", "forest", "gbm", "linear", "forest"],
            "n": [1] * 6,
            "mae": [2.0, 3.0, 2.9, 2.5, 3.5, 3.0],
        }
    )
    kinds, note = challenger_vs_champion(
        {"rio": "gbm", "santos": "forest"}, {"rio": "forest", "santos": "linear"}, res
    )
    assert kinds == {"rio": "gbm", "santos": "forest"}  # both won the latest fold "b"
    kinds2, _ = challenger_vs_champion({"rio": "forest"}, {"rio": "gbm"}, res)
    assert kinds2 == {"rio": "gbm"}  # forest lost the latest fold: keep gbm
    assert challenger_vs_champion({"rio": "x"}, None, res)[0] == {"rio": "x"}
