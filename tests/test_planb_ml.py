"""Champion rule and served-predictor round trip (synthetic data only)."""

from __future__ import annotations

from pathlib import Path

import numpy as np
import polars as pl

from features.queue import FEATURES
from ml.planb import ChampionMeta, fit_gbm, load_champion, predict, save_champion
from scripts.planb_train import choose


def test_model_is_champion_only_if_it_beats_both_baselines_everywhere() -> None:
    wins = {
        "rio": {"gbm": 2.0, "persistence": 2.5, "seasonal": 3.0},
        "santos": {"gbm": 3.0, "persistence": 3.5, "seasonal": 3.2},
    }
    assert choose(wins)[0] == "gbm"
    loses_one = {
        "rio": {"gbm": 2.0, "persistence": 2.5, "seasonal": 3.0},
        "santos": {"gbm": 3.6, "persistence": 3.5, "seasonal": 3.7},
    }
    kind, reason = choose(loses_one)
    assert kind == "persistence"
    assert "santos" in reason


def _rows(n: int = 200) -> pl.DataFrame:
    rng = np.random.default_rng(0)
    data = {f: rng.integers(0, 30, n).astype(float) for f in FEATURES}
    data["target"] = data["anchored"] + rng.normal(0, 1, n)
    return pl.DataFrame(data)


def test_baselines_read_their_columns() -> None:
    rows = _rows(5)
    assert np.allclose(predict("persistence", rows), rows["anchored"].to_numpy())
    assert np.allclose(predict("seasonal", rows), rows["seasonal_median"].to_numpy())


def test_champion_round_trip(tmp_path: Path) -> None:
    rows = _rows()
    model = fit_gbm(rows)
    meta = ChampionMeta(kind="gbm", version=7, trained_until="2026-12-01 00:00:00+00:00")
    save_champion(tmp_path / "champion", meta, model)
    meta2, model2 = load_champion(tmp_path / "champion")
    assert meta2.version == 7 and meta2.kind == "gbm"
    assert np.allclose(predict("gbm", rows, model), predict("gbm", rows, model2))

    # replacing the champion keeps one backup and swaps atomically
    save_champion(tmp_path / "champion", ChampionMeta("persistence", 8, "x"))
    meta3, model3 = load_champion(tmp_path / "champion")
    assert meta3.kind == "persistence" and model3 is None
    assert (tmp_path / "champion.old" / "meta.json").exists()
