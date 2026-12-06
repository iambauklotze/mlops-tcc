"""Plan B (P-22): build the hourly queue dataset and evaluate with weekly walk-forward.

Baselines:
- persistence: queue at t + 12 h = queue at t;
- seasonal: median of the queue at the same clock hour on the previous 7 days.

Run: python -m scripts.planb_eval [--data-dir data]
Writes data/derived/planb_dataset.parquet and prints MAE per port and fold.
"""

from __future__ import annotations

import argparse
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path

import polars as pl
import yaml

from features.episodes import extract_episodes
from features.geofences import classify_positions, load_geofences
from features.queue import QueueParams, build_dataset, hourly_counts, vessel_states
from features.treated import load_positions

FOLD_DAYS = 7


def folds(df: pl.DataFrame, first_test: datetime, days: int = FOLD_DAYS):
    """Weekly walk-forward: (name, train, test). Train only uses matured labels."""
    end = df["t"].max()
    start = first_test
    while start < end:
        stop = start + timedelta(days=days)
        train = df.filter(pl.col("target_time") < start)
        test = df.filter((pl.col("t") >= start) & (pl.col("t") < stop))
        if test.height:
            yield f"{start:%d/%m}–{min(stop, end):%d/%m}", train, test
        start = stop


def mae(y: pl.Series, yhat: pl.Series) -> float:
    return float((y - yhat).abs().mean())


def build(data_dir: Path, config: Path, geofences: Path, params: QueueParams) -> pl.DataFrame:
    ports = yaml.safe_load(config.read_text(encoding="utf-8"))["ports"]
    boxes = {k: v["bbox"] for k, v in ports.items()}
    pos = load_positions(data_dir, cargo_tanker_only=True)
    zoned = classify_positions(pos, load_geofences(geofences))
    episodes = extract_episodes(zoned, boxes)
    start = pos["ts"].min().replace(minute=0, second=0, microsecond=0) + timedelta(hours=1)
    end = pos["ts"].max().replace(minute=0, second=0, microsecond=0)
    counts = hourly_counts(vessel_states(zoned, params), list(boxes), start, end, params)
    return build_dataset(counts, episodes, params)


def evaluate_baselines(df: pl.DataFrame, first_test: datetime) -> pl.DataFrame:
    rows = []
    for name, _train, test in folds(df, first_test):
        for port in sorted(test["port"].unique().to_list()):
            t = test.filter(pl.col("port") == port)
            rows.append(
                {
                    "fold": name,
                    "port": port,
                    "n": t.height,
                    "queue_mean": float(t["target"].mean()),
                    "persistence": mae(t["target"], t["anchored"].cast(pl.Float64)),
                    "seasonal": mae(t["target"], t["seasonal_median"]),
                }
            )
    return pl.DataFrame(rows)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--data-dir", type=Path, default=Path("data"))
    ap.add_argument("--config", type=Path, default=Path("config/collect.yaml"))
    ap.add_argument("--geofences", type=Path, default=Path("config/geofences.yaml"))
    ap.add_argument("--first-test", default="2026-11-17")
    args = ap.parse_args(argv)

    df = build(args.data_dir, args.config, args.geofences, QueueParams())
    out = args.data_dir / "derived" / "planb_dataset.parquet"
    out.parent.mkdir(parents=True, exist_ok=True)
    df.write_parquet(out)
    print(f"dataset: {df.height} rows, {df['t'].min()} to {df['t'].max()} -> {out}")

    first = datetime.fromisoformat(args.first_test).replace(tzinfo=UTC)
    res = evaluate_baselines(df, first)
    with pl.Config(tbl_rows=50, tbl_width_chars=160, float_precision=2):
        print(res)
        print(
            res.group_by("port")
            .agg(
                pl.col("queue_mean").mean(),
                (pl.col("persistence") * pl.col("n")).sum() / pl.col("n").sum(),
                (pl.col("seasonal") * pl.col("n")).sum() / pl.col("n").sum(),
            )
            .sort("port")
        )
    return 0


if __name__ == "__main__":
    sys.exit(main())
