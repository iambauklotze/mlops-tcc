"""Champion rule (P-26) and served-predictor round trip, on SYNTHETIC data only."""

from __future__ import annotations

from pathlib import Path

import numpy as np
import polars as pl

from features.queue import FEATURES
from ml.planb import MODELS, ChampionMeta, fit, load_champion, predict, save_champion
from scripts.planb_train import choose


def test_champion_is_chosen_per_port() -> None:
    scores = {
        "rio": {"persistence": 2.8, "seasonal": 3.8, "forest": 2.6, "linear": 3.6},
        "santos": {"persistence": 3.6, "seasonal": 3.7, "forest": 3.62, "linear": 3.5},
    }
    kinds, _ = choose(scores)
    assert kinds == {"rio": "forest", "santos": "linear"}


def test_baseline_is_served_when_no_model_beats_both() -> None:
    scores = {"rio": {"persistence": 2.8, "seasonal": 2.7, "forest": 2.75, "gbm": 3.0}}
    kinds, reason = choose(scores)
    assert kinds == {"rio": "seasonal"}  # forest beats persistence but not seasonal
    assert "no model" in reason


def _rows(n: int = 200) -> pl.DataFrame:
    rng = np.random.default_rng(0)
    data = {f: rng.integers(0, 30, n).astype(float) for f in FEATURES}
    data["target"] = data["anchored"] + rng.normal(0, 1, n)
    return pl.DataFrame(data)


def test_models_forecast_now_plus_change() -> None:
    rows = _rows()
    for kind in MODELS:
        yhat = predict(kind, rows, fit(kind, rows))
        assert yhat.shape == (rows.height,) and (yhat >= 0).all()
        # target = now + small noise, so a model of the change stays close to now
        assert np.mean(np.abs(yhat - rows["anchored"].to_numpy())) < 2.0


def test_baselines_read_their_columns() -> None:
    rows = _rows(5)
    assert np.allclose(predict("persistence", rows), rows["anchored"].to_numpy())
    assert np.allclose(predict("seasonal", rows), rows["seasonal_median"].to_numpy())


def test_champion_round_trip(tmp_path: Path) -> None:
    rows = _rows()
    models = {"forest": fit("forest", rows)}
    meta = ChampionMeta(
        kinds={"rio": "forest", "santos": "persistence"}, version=7, trained_until="x"
    )
    save_champion(tmp_path / "champion", meta, models)
    meta2, models2 = load_champion(tmp_path / "champion")
    assert meta2.kinds == meta.kinds and set(models2) == {"forest"}
    assert np.allclose(
        predict("forest", rows, models["forest"]), predict("forest", rows, models2["forest"])
    )

    save_champion(tmp_path / "champion", ChampionMeta({"rio": "seasonal"}, 8, "y"), {})
    meta3, models3 = load_champion(tmp_path / "champion")
    assert meta3.version == 8 and models3 == {}
    assert (tmp_path / "champion.old" / "meta.json").exists()
