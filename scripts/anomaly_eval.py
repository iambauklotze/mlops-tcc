"""Evaluate flow-anomaly detectors on SYNTHETIC injected anomalies (P-18 section 10).

The real hourly series (Plan B dataset) receive injected anomalies (labelled as
synthetic). Robust z-score (main) and Isolation Forest (comparison) are scored by
event recall, hour precision and false alarms per day, over several random seeds.
Results are logged to MLflow (experiment "flow-anomalies").

Run: python -m scripts.anomaly_eval [--data-dir data] [--seeds 5]
"""

from __future__ import annotations

import argparse
import sys
import warnings
from pathlib import Path

import mlflow
import polars as pl

from features.queue import QueueParams
from ml.anomaly import iforest_flags, inject, score, zscore_flags
from scripts.planb_eval import build


def evaluate(df: pl.DataFrame, seeds: int) -> pl.DataFrame:
    rows = []
    for seed in range(seeds):
        injected, log = inject(df, seed=seed)
        z = zscore_flags(injected)
        f = iforest_flags(injected, seed=seed)
        merged = injected.select("port", "t", "synthetic_anomaly").join(z, on=["port", "t"])
        merged = merged.join(f, on=["port", "t"])
        for port in sorted(merged["port"].unique().to_list()):
            m = merged.filter(pl.col("port") == port).sort("t")
            inj = [i for p, i in log if p == port]
            label = m["synthetic_anomaly"].to_numpy()
            for method, col in (("z-score robusto", "z_flag"), ("isolation forest", "if_flag")):
                rows.append(
                    {"seed": seed, "port": port, "metodo": method}
                    | score(m[col].to_numpy(), label, inj)
                )
    return pl.DataFrame(rows)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--data-dir", type=Path, default=Path("data"))
    ap.add_argument("--config", type=Path, default=Path("config/collect.yaml"))
    ap.add_argument("--geofences", type=Path, default=Path("config/geofences.yaml"))
    ap.add_argument("--seeds", type=int, default=5)
    args = ap.parse_args(argv)
    warnings.filterwarnings("ignore", category=UserWarning)

    df = build(args.data_dir, args.config, args.geofences, QueueParams())
    res = evaluate(df, args.seeds)
    summary = (
        res.group_by("port", "metodo")
        .agg(
            pl.col(c).mean().round(3)
            for c in ("recall_eventos", "precisao_horas", "alarmes_falsos_dia")
        )
        .sort("port", "metodo")
    )

    store = (args.data_dir / "mlflow").resolve()
    mlflow.set_tracking_uri(f"sqlite:///{store / 'mlflow.db'}")
    if mlflow.get_experiment_by_name("flow-anomalies") is None:
        mlflow.create_experiment("flow-anomalies", artifact_location=(store / "artifacts").as_uri())
    mlflow.set_experiment("flow-anomalies")
    with mlflow.start_run(run_name="synthetic-injection-eval"):
        mlflow.log_params(
            {"seeds": args.seeds, "data": "real series + SYNTHETIC injected anomalies"}
        )
        for r in summary.iter_rows(named=True):
            key = f"{r['port']}_{'z' if r['metodo'].startswith('z') else 'iforest'}"
            for m in ("recall_eventos", "precisao_horas", "alarmes_falsos_dia"):
                mlflow.log_metric(f"{m}_{key}", r[m])
        mlflow.log_text(res.write_csv(), "by_seed.csv")

    with pl.Config(tbl_rows=20, float_precision=3, tbl_width_chars=120):
        print("Anomalias SINTÉTICAS injetadas em séries reais;", args.seeds, "sementes")
        print(summary)
    return 0


if __name__ == "__main__":
    sys.exit(main())
